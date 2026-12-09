"""因子實戰追蹤（模擬交易 vs 回測預期）。每個交易日盤後：
1. update：抓當日全市場資料追加到 factor/panel/daily_<年>.parquet；每月 11–16 日補上月營收；每週一補最新一季季報
2. track：依 factor/selected.json 的各因子設定，每 cohort_every 個交易日開一批模擬單（當日選股、隔日收盤進場，
   持有 20／60 日，用與回測完全相同的稅費滑價算法）；名單在開單當下寫死，之後不會被資料更正改變
   → factor/live/state.json、factor/live.md、Firestore twsa_factor/live（App 實戰追蹤頁）
3. 開始追蹤滿 eval_months 個月 → 產出 factor/live-eval-<日期>.md（只產一次）並 Telegram 通知
日誌與 Telegram 不含績效數字。
python -m twalert.factor.live [update|track|all]"""
from __future__ import annotations
import argparse
import json
from datetime import date, datetime
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from .. import history as store
from ..data.notify import telegram
from . import fetch as F
from . import panel as P
from .backtest import Engine

TZ = ZoneInfo("Asia/Taipei")
STATE = "factor/live/state.json"


# ---------- 1. 資料更新 ----------
def _append(path, df: pd.DataFrame, keys: list[str]):
    if path.exists():
        old = pd.read_parquet(path)
        df = pd.concat([old, df], ignore_index=True)
    df.drop_duplicates(keys, keep="last").to_parquet(path, index=False)


def update(today: date) -> None:
    root = store.root() / "factor" / "panel"
    root.mkdir(parents=True, exist_ok=True)
    # 從面板最後一天的隔天補到今天（漏跑幾天也會補上，最多 15 個平日）
    # 當年度新資料按月切檔（daily_<年>m<月>.parquet），避免每天整檔重寫 7MB 讓 repo 膨脹
    files = sorted(root.glob(f"daily_{today.year - 1}*.parquet")) + sorted(root.glob(f"daily_{today.year}*.parquet"))
    last = max((pd.read_parquet(f, columns=["date"])["date"].max().date() for f in files), default=today)
    d, k = min(last + pd.Timedelta(days=1).to_pytimedelta(), today), 0
    while d <= today and k < 15:
        if d.weekday() < 5:
            k += 1
            df, miss = F.fetch_day(d)
            if df is None:
                print(f"{d} 非交易日或尚未公布")
            else:
                df = df[df["code"].map(F.keep_code)]
                for c in ("ret", "fhold"):
                    df[c] = df[c].astype("float32")
                _append(root / f"daily_{d.year}m{d.month:02d}.parquet", df, ["date", "code"])
                print(f"{d} 日資料 {len(df)} 檔，缺 {miss or '無'}")
        d += pd.Timedelta(days=1).to_pytimedelta()
    if 11 <= today.day <= 16:
        y, m = (today.year, today.month - 1) if today.month > 1 else (today.year - 1, 12)
        rows = []
        for typ in ("sii", "otc"):
            for k in (0, 1):
                try:
                    r = F.http.get(f"{F.MOPS}/nas/t21/{typ}/t21sc03_{y - 1911}_{m}_{k}.html")
                    r.encoding = "big5"
                    rows.append(F.parse_revenue_html(r.text).assign(ym=y * 100 + m))
                except Exception as e:  # noqa: BLE001
                    print(f"月營收 {typ}_{k} 失敗：{type(e).__name__}")
        if rows:
            _append(root / f"revenue_{y}.parquet", pd.concat(rows, ignore_index=True), ["ym", "code"])
            print(f"月營收 {y}-{m:02d} 更新")
    F.run_exright(today.year, root / f"exright_{today.year}.parquet")
    if today.weekday() == 0:
        for y in sorted({today.year, today.year - 1}):
            F.run_fin(y, root / f"fin_{y}.parquet")


# ---------- 2. 追蹤 ----------
def _net(eng: Engine, codes: list[str], i: int, H: int) -> tuple[float, float]:
    rs = [eng.trade(eng.cols[c], i, H) if c in eng.cols else 0.0 for c in codes]
    return float(np.mean(rs)), eng.trade(eng.bi, i, H, etf=True)


def _mtm(eng: Engine, codes: list[str], i: int, upto: int) -> float | None:
    e = i + 1
    if upto <= e:
        return None
    v = []
    for c in codes:
        j = eng.cols.get(c)
        v.append(1.0 if j is None or not eng.traded[e, j] else eng.A[upto, j] / eng.A[e, j])
    return float(np.mean(v) - 1)


def track(today: date | None = None) -> dict | None:
    sel = store.read_json("factor/selected.json")
    cfg = store.params("factor")
    if not sel or not cfg:
        print("尚無 factor/selected.json（先跑 factor-backtest）")
        return None
    lc = cfg["live"]
    p = P.load(store.root())
    eng = Engine(p, cfg)
    st = store.read_json(STATE) or {"start": None, "cohorts": [], "evaluated": None}
    di = {d.date().isoformat(): k for k, d in enumerate(p.dates)}
    last_i = len(p.dates) - 1
    t = p.dates[last_i].date().isoformat()
    # 開新批次
    prev = max((c["signal"] for c in st["cohorts"]), default=None)
    gap = last_i - di[prev] if prev in di else None
    if prev != t and (gap is None or gap >= lc["cohort_every"]):
        st["start"] = st["start"] or t
        for s in sel["selected"]:
            spec = {"factors": [tuple(f) for f in s["spec"]["factors"]]}
            pk = eng.picks(eng.prep(eng.score(spec)), last_i, s["n"])
            if not pk:
                continue
            names = list(p.close.columns)
            for H in cfg["horizons"]:
                st["cohorts"].append({"key": s["key"], "H": H, "signal": t, "codes": [names[j] for j in pk],
                                      "status": "open"})
    # 結算
    for c in st["cohorts"]:
        i = di.get(c["signal"])
        if i is None or c["status"] == "closed":
            continue
        if i + 1 + c["H"] <= last_i:
            c["ret"], c["bench"] = _net(eng, c["codes"], i, c["H"])
            c["status"], c["exit"] = "closed", p.dates[i + 1 + c["H"]].date().isoformat()
        else:
            c["mtm"] = _mtm(eng, c["codes"], i, last_i)
    store.write_json(STATE, st)
    summ = summarize(st, sel, cfg)
    summ["date"] = t
    (store.root() / "factor" / "live.md").write_text(render(summ, "實戰追蹤（模擬）"), "utf-8")
    from ..data.store import col, firestore
    db = firestore()
    if db is not None:
        db.collection(col("factor")).document("live").set(json.loads(json.dumps(summ, default=str)))
    # 3. 滿 N 個月 → 評估報告
    if st["start"] and not st.get("evaluated"):
        due = pd.Timestamp(st["start"]) + pd.DateOffset(months=lc["eval_months"])
        if pd.Timestamp(t) >= due:
            path = f"factor/live-eval-{t.replace('-', '')}.md"
            (store.root() / path).write_text(render(summ, f"實戰追蹤 {lc['eval_months']} 個月評估報告", final=True), "utf-8")
            st["evaluated"] = t
            store.write_json(STATE, st)
            telegram(f"因子實戰追蹤已滿 {lc['eval_months']} 個月，評估報告已產生（私人 repo {path}，App 回測頁也可看）。")
    print(f"追蹤：{len(st['cohorts'])} 批（未結 {sum(c['status'] == 'open' for c in st['cohorts'])}）")
    return summ


def summarize(st: dict, sel: dict, cfg: dict) -> dict:
    rows = []
    for s in sel["selected"]:
        r = {"key": s["key"], "label": s["label"], "verdict": s["verdict"], "h": {}}
        for H in cfg["horizons"]:
            cs = [c for c in st["cohorts"] if c["key"] == s["key"] and c["H"] == H]
            done = [c for c in cs if c["status"] == "closed"]
            exp = s["expect"].get(str(H), {})
            x = {"open": len(cs) - len(done), "closed": len(done),
                 "exp_ret": exp.get("ret"), "exp_win": exp.get("win"), "exp_excess": exp.get("excess")}
            if done:
                rr = np.array([c["ret"] for c in done]) * 100
                bb = np.array([c["bench"] for c in done]) * 100
                x.update(ret=round(rr.mean(), 2), win=round((rr > 0).mean() * 100, 1),
                         excess=round((rr - bb).mean(), 2), bench=round(bb.mean(), 2))
                if x["exp_ret"] is not None:
                    x["gap"] = round(x["ret"] - x["exp_ret"], 2)
                    sd = exp.get("sd")
                    if sd:
                        x["z"] = round(x["gap"] / (sd / np.sqrt(len(done))), 2)
            mt = [c["mtm"] for c in cs if c["status"] == "open" and c.get("mtm") is not None]
            if mt:
                x["open_mtm"] = round(float(np.mean(mt)) * 100, 2)
            r["h"][str(H)] = x
        rows.append(r)
    return {"start": st["start"], "rows": rows, "horizons": cfg["horizons"], "updated": datetime.now(TZ).isoformat(timespec="minutes")}


def judge(x: dict) -> str:
    if not x.get("closed"):
        return "尚無結算"
    z = x.get("z")
    if z is None:
        return "—"
    if z <= -2:
        return "明顯低於回測"
    if z >= 2:
        return "明顯優於回測"
    return "在回測預期範圍內"


def render(s: dict, title: str, final: bool = False) -> str:
    L = [f"# 因子{title}（{s.get('date')}）", "", f"- 追蹤起日：{s['start']}；每批於訊號日隔日收盤進場、持有到期結算（扣稅費滑價）",
         "- 預期＝回測驗證期平均；落差＝實際 − 預期；z＝落差 ÷（回測標準差／√批數），|z| ≥ 2 視為明顯偏離", ""]
    for H in s["horizons"]:
        L += [f"## 持有 {H} 日", "", "| 因子 | 回測判定 | 已結算批 | 實際報酬 | 預期報酬 | 落差 | z | 實際勝率 | 預期勝率 | 超額(對0050) | 未結算浮動 | 評估 |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for r in s["rows"]:
            x = r["h"][str(H)]
            L.append(f"| {r['label']} | {r['verdict']} | {x['closed']} | {x.get('ret', '–')} | {x.get('exp_ret', '–')} | "
                     f"{x.get('gap', '–')} | {x.get('z', '–')} | {x.get('win', '–')} | {x.get('exp_win', '–')} | "
                     f"{x.get('excess', '–')} | {x.get('open_mtm', '–')} | {judge(x)} |")
        L.append("")
    if final:
        L += ["## 結論", "",
              "- 「在回測預期範圍內」：可繼續使用，持續追蹤；「明顯低於回測」：回測可能過度擬合或市況改變，建議停用或降低權重。",
              "- 3 個月樣本仍少（60 日持有約只有 1 批結算），結論以 20 日為主、60 日僅供參考。"]
    return "\n".join(L)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("what", nargs="?", default="all", choices=["update", "track", "all"])
    ap.add_argument("--date")
    a = ap.parse_args(argv)
    d = date.fromisoformat(a.date) if a.date else datetime.now(TZ).date()
    if a.what in ("update", "all"):
        update(d)
    if a.what in ("track", "all"):
        track()


if __name__ == "__main__":
    main()
