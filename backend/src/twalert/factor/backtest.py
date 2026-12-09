"""十年因子比較回測：前段找參數、後段驗證。設定全在私人 repo params/factor.json（程式不含數值預設）。
・每 sample_every 個交易日取一次訊號：t 日收盤算分數 → 流動性合格股取前 N 名 → t+1 收盤等權買進，持有 H 日
・報酬扣手續費（買賣各一次）、證交稅、滑價（依流動性分級）；下市股以最後成交價出場並扣 delist_haircut
・與同期 0050（同樣扣稅費滑價）比較；最大跌幅取「每 H 日換股一次」的每日淨值曲線
・驗證期鎖定：找參數時面板被截斷在分界日之前（程式上看不到驗證期資料）；分界日寫入 factor/locked.json，
  之後變更需 --relock 並在報告註明；每次執行與參數組合數記在 factor/trials.jsonl，報告列出累計數量。
python -m twalert.factor.backtest [--relock]
報告：私人 repo backtest/factor/report.md"""
from __future__ import annotations
import argparse
import hashlib
import itertools
import json
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from ..config import FEE_RATE, TAX_ETF, TAX_STOCK
from .. import history as store
from . import panel as P

NAMES = {"foreign": "外資買超", "trust": "投信買超", "fhold": "外資持股比例變化", "revenue": "月營收年增率",
         "momentum": "價格動能", "roe": "ROE 品質"}
TZ = ZoneInfo("Asia/Taipei")


# ---------- 基本運算 ----------
def truncate(p: P.Panel, n: int) -> P.Panel:
    """只保留前 n 個交易日（找參數用；之後的資料在程式上不可見）。"""
    cut = p.dates[n - 1]
    rev = fin = None
    if p.revenue is not None:
        rev = p.revenue[P.rev_avail(p.revenue["ym"]).values <= cut]
    if p.fin is not None:
        fin = p.fin[P.fin_avail(p.fin["year"].astype(int), p.fin["season"].astype(int)).values <= cut]
    sl = lambda m: m.iloc[:n]  # noqa: E731
    last = p.last.clip(upper=n - 1)
    return P.Panel(p.dates[:n], sl(p.close), sl(p.adj), sl(p.value), sl(p.fnet), sl(p.tnet), sl(p.fhold),
                   last, rev, fin)


class Engine:
    def __init__(self, p: P.Panel, cfg: dict):
        self.p, self.cfg = p, cfg
        self.adjf = p.adj.ffill()
        self.A = self.adjf.to_numpy()
        self.traded = p.traded.to_numpy()
        self.adv = P.adv(p, cfg["adv_days"])
        self.elig = (p.traded & (self.adv >= cfg["min_adv"])).drop(columns=[P.BENCH], errors="ignore")
        self.cols = {c: i for i, c in enumerate(p.close.columns)}
        self.last = p.last.reindex(p.close.columns).to_numpy()
        self.n = len(p.dates)
        s = cfg["slippage"]
        self.slip = np.where(self.adv.to_numpy() >= s["low_liq_adv"], s["base"], s["low_liq"])
        self.bi = self.cols.get(P.BENCH)

    def score(self, spec: dict) -> pd.DataFrame:
        """spec: {"factors": [(name, prm), ...]}；多因子取橫斷面百分位平均。"""
        fs = spec["factors"]
        if len(fs) == 1:
            return P.factor(self.p, *fs[0]).reindex(columns=self.elig.columns).where(self.elig)
        ranks = [P.factor(self.p, n, prm).reindex(columns=self.elig.columns).where(self.elig).rank(axis=1, pct=True)
                 for n, prm in fs]
        out = ranks[0]
        for r in ranks[1:]:
            out = out + r
        return out / len(ranks)

    def picks(self, sc, i: int, n: int) -> list[int]:
        """sc: score() 結果或 prep() 後的 (陣列, 欄位位置)。"""
        arr, ci = sc if isinstance(sc, tuple) else self.prep(sc)
        row = arr[i]
        ok = np.flatnonzero(~np.isnan(row))
        if len(ok) < n:
            return []
        top = ok[np.argsort(-row[ok], kind="stable")[:n]]
        return [int(ci[k]) for k in top]

    def prep(self, sc: pd.DataFrame):
        return sc.to_numpy(dtype="float64"), np.array([self.cols[c] for c in sc.columns])

    def trade(self, j: int, i: int, H: int, etf: bool = False) -> float:
        """t=i 訊號，i+1 收盤進、i+1+H 收盤出的淨報酬。進場日沒成交 → 該格現金 0。"""
        e, x = i + 1, i + 1 + H
        if not self.traded[e, j] or np.isnan(self.A[e, j]):
            return 0.0
        g = self.A[x, j] / self.A[e, j]
        if self.last[j] < x and self.last[j] < self.n - 6:  # 持有期間下市
            g *= 1 - self.cfg["delist_haircut"]
        sl = self.slip[i, j] if not np.isnan(self.slip[i, j]) else self.cfg["slippage"]["low_liq"]
        tax = TAX_ETF if etf else TAX_STOCK
        return g * (1 - FEE_RATE - tax - sl) / (1 + FEE_RATE + sl) - 1

    def samples(self, i0: int, i1: int, H: int) -> list[int]:
        """訊號日 i（i0 ≤ i），出場日 i+1+H ≤ i1。"""
        return [i for i in range(i0, i1 - H) if (i - i0) % self.cfg["sample_every"] == 0 and i + 1 + H <= i1]

    def run(self, sc, n: int, H: int, i0: int, i1: int) -> pd.DataFrame:
        sc = sc if isinstance(sc, tuple) else self.prep(sc)
        rows = []
        for i in self.samples(i0, i1, H):
            pk = self.picks(sc, i, n)
            if not pk:
                continue
            r = float(np.mean([self.trade(j, i, H) for j in pk]))
            b = self.trade(self.bi, i, H, etf=True)
            rows.append((self.p.dates[i], r, b))
        return pd.DataFrame(rows, columns=["d", "r", "b"])

    def curve(self, sc: pd.DataFrame | None, n: int, H: int, i0: int, i1: int) -> pd.Series:
        """每 H 日換股一次的每日淨值（sc=None → 0050）。"""
        sc = sc if sc is None or isinstance(sc, tuple) else self.prep(sc)
        nav, vals, idx = 1.0, [], []
        i = i0
        while i + 1 + H <= i1:
            e, x = i + 1, i + 1 + H
            pk = [self.bi] if sc is None else self.picks(sc, i, n)
            if pk:
                ok = [j for j in pk if self.traded[e, j]]
                sl = np.nanmean([self.slip[i, j] for j in ok]) if ok else 0.0
                sl = 0.0 if np.isnan(sl) else sl
                tax = TAX_ETF if sc is None else TAX_STOCK
                path = np.ones(x - e + 1) * (len(pk) - len(ok))
                for j in ok:
                    path += self.A[e:x + 1, j] / self.A[e, j]
                path = path / len(pk) / (1 + FEE_RATE + sl)
                path[-1] *= 1 - FEE_RATE - tax - sl
                vals += list(nav * path)
                idx += list(self.p.dates[e:x + 1])
                nav = vals[-1]
            i = x - 1
        return pd.Series(vals, index=idx)


def mdd(s: pd.Series) -> float:
    if s.empty:
        return float("nan")
    s = pd.concat([pd.Series([1.0]), s.reset_index(drop=True)])
    return float((s / s.cummax() - 1).min() * 100)


def tstat(x: pd.Series, step: int) -> float:
    x = x.iloc[::max(1, step)].dropna()
    return float(x.mean() / x.std(ddof=1) * np.sqrt(len(x))) if len(x) > 2 and x.std(ddof=1) > 0 else float("nan")


def stats(df: pd.DataFrame, H: int, every: int) -> dict:
    if df.empty:
        return {"n": 0}
    ex = df["r"] - df["b"]
    return {"n": int(len(df)), "ret": round(df["r"].mean() * 100, 2), "win": round((df["r"] > 0).mean() * 100, 1),
            "b_ret": round(df["b"].mean() * 100, 2), "b_win": round((df["b"] > 0).mean() * 100, 1),
            "excess": round(ex.mean() * 100, 2), "beat": round((ex > 0).mean() * 100, 1),
            "t": round(tstat(ex, H // every), 2), "sd": round(float(df["r"].std(ddof=1)) * 100, 2) if len(df) > 1 else None}


# ---------- 參數網格 ----------
def grid_specs(cfg: dict) -> list[tuple[str, dict]]:
    out = []
    for name, g in cfg["grid"].items():
        keys = list(g)
        for vals in itertools.product(*(g[k] for k in keys)):
            out.append((name, dict(zip(keys, vals))))
    return out


def objective(s20: dict, s60: dict) -> float:
    if not s20.get("n") or not s60.get("n"):
        return -1e9
    return s20["excess"] + s60["excess"] / 3


def tune(p: P.Panel, cfg: dict, split_i: int, i0: int) -> tuple[dict, list[dict], int]:
    """只用分界日前的資料（截斷面板）找參數。回傳各因子／組合最佳設定、全部結果、測試組合數。"""
    tp = truncate(p, split_i)
    eng = Engine(tp, cfg)
    H20, H60 = cfg["horizons"]
    res, best = [], {}
    tested = 0

    def ev(label, spec):
        nonlocal tested
        sc = eng.prep(eng.score(spec))
        for n in cfg["top_n"]:
            tested += 1
            s20 = stats(eng.run(sc, n, H20, i0, split_i - 1), H20, cfg["sample_every"])
            s60 = stats(eng.run(sc, n, H60, i0, split_i - 1), H60, cfg["sample_every"])
            o = objective(s20, s60)
            res.append({"label": label, "spec": spec, "n": n, "obj": round(o, 3), "s20": s20, "s60": s60})
            if o > best.get(label, {}).get("obj", -1e18):
                best[label] = {"spec": spec, "n": n, "obj": o}

    for name, prm in grid_specs(cfg):
        ev(name, {"factors": [(name, prm)]})
    for label, members in cfg["combos"].items():
        ev(label, {"factors": [best[m]["spec"]["factors"][0] for m in members if m in best]})
    return best, res, tested


def evaluate(p: P.Panel, cfg: dict, label: str, b: dict, i0: int, i1: int) -> dict:
    eng = Engine(p, cfg)
    sc = eng.prep(eng.score(b["spec"]))
    out = {}
    for H in cfg["horizons"]:
        st = stats(eng.run(sc, b["n"], H, i0, i1), H, cfg["sample_every"])
        st["mdd"] = round(mdd(eng.curve(sc, b["n"], H, i0, i1)), 1)
        st["b_mdd"] = round(mdd(eng.curve(None, 1, H, i0, i1)), 1)
        out[H] = st
    return out


def verdict(v: dict, cfg: dict) -> str:
    H20, H60 = cfg["horizons"]
    a, b = v.get(H20, {}), v.get(H60, {})
    if not a.get("n") or not b.get("n"):
        return "資料不足"
    rule = cfg["valid_rule"]
    pos20, pos60 = a["excess"] > rule["min_excess"], b["excess"] > rule["min_excess"]
    if pos20 and pos60 and a["t"] >= rule["min_t"]:
        return "✅ 仍有效"
    if pos20 or pos60:
        return "⚠️ 部分有效"
    return "❌ 失效"


# ---------- 鎖定與紀錄 ----------
def lock_and_log(cfg: dict, tested: int, relock: bool) -> dict:
    gh = hashlib.sha1(json.dumps({k: cfg[k] for k in ("grid", "combos", "top_n", "horizons", "min_adv", "slippage",
                                                       "sample_every", "adv_days", "delist_haircut")},
                                 sort_keys=True, default=str).encode()).hexdigest()[:10]
    lk = store.read_json("factor/locked.json")
    if lk and lk["split"] != cfg["split"] and not relock:
        sys.exit(f"驗證期分界已鎖定為 {lk['split']}，params 改成 {cfg['split']}；確定要改請加 --relock（報告會註明）")
    if not lk or relock:
        lk = {"split": cfg["split"], "start": cfg["start"], "locked_at": datetime.now(TZ).isoformat(timespec="seconds"),
              "relocks": (lk or {}).get("relocks", 0) + (1 if lk else 0)}
        store.write_json("factor/locked.json", lk)
    p = store.root() / "factor" / "trials.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"at": datetime.now(TZ).isoformat(timespec="seconds"), "grid": gh, "tested": tested,
                            "split": cfg["split"]}) + "\n")
    runs = [json.loads(x) for x in p.read_text("utf-8").splitlines() if x.strip()]
    uniq = {r["grid"]: r["tested"] for r in runs}
    return {"lock": lk, "grid": gh, "runs": len(runs), "grids": len(uniq), "total_tested": sum(uniq.values())}


# ---------- 報告 ----------
def describe(spec: dict, n: int) -> str:
    parts = []
    for name, prm in spec["factors"]:
        parts.append(NAMES.get(name, name) + "(" + ",".join(f"{k}={v}" for k, v in prm.items()) + ")")
    return " + ".join(parts) + f"，前 {n} 名"


def report(meta: dict, rows: list[dict], cfg: dict, audit: dict, res: list[dict]) -> str:
    H20, H60 = cfg["horizons"]
    L = [f"# 十年因子比較回測（{meta['generated']}）", "",
         f"- 期間：{meta['start']} ~ {meta['end']}；找參數 {meta['start']} ~ {meta['split_prev']}（約 7 年），"
         f"驗證 {meta['split']} ~ {meta['end']}（約 3 年，鎖定）",
         f"- 進出場：t 日收盤算訊號、t+1 收盤等權買進、持有 {H20}／{H60} 個交易日；每 {cfg['sample_every']} 個交易日取一次樣本；報酬含除權息（總報酬）",
         f"- 成本：手續費 {FEE_RATE*100:.4f}%×2、證交稅 股票 {TAX_STOCK*100:.1f}%／0050 {TAX_ETF*100:.1f}%、"
         f"滑價每邊 {cfg['slippage']['base']*100:.2f}%（日均成交 < {cfg['slippage']['low_liq_adv']/1e8:.1f} 億改 "
         f"{cfg['slippage']['low_liq']*100:.2f}%）", "",
         "## 偏差檢查", "",
         f"1. 存活者偏差：每日全市場快照（含管理股票），共 {audit['codes']} 檔，其中 {audit['delisted']} 檔在期間內停止交易（下市／合併），"
         f"持有中下市以最後成交價出場並扣 {cfg['delist_haircut']*100:.0f}%。",
         f"2. 偷看未來：月營收次月 {P.REV_AVAIL_DAY} 日起才用；季報 Q1→6/1、Q2→9/1、Q3→12/1、年報→次年 4/1 起才用（皆晚於法定期限）；"
         "法人與持股為當日盤後資料、隔日收盤才進場。",
         f"3. 流動性：近 {cfg['adv_days']} 日平均成交金額 ≥ {cfg['min_adv']/1e6:.0f} 百萬元才可入選，並計滑價。",
         f"4. 驗證期鎖定：分界日 {audit['lock']['split']}（{audit['lock']['locked_at']} 鎖定，變更 {audit['lock']['relocks']} 次）；"
         f"找參數時程式只拿得到分界日前資料。本次測試 **{audit['tested']}** 組參數；"
         f"歷次累計 {audit['grids']} 種網格、共 **{audit['total_tested']}** 組，驗證結果已被查看 {audit['runs']} 次。",
         "5. 實戰追蹤：見 factor/live.md（每日自動），滿 3 個月產出 factor/live-eval-*.md。", "",
         "## 結果（驗證期）", "",
         f"報酬為扣稅費滑價後每筆平均（%），勝率＝報酬 > 0 的比例，超額＝減同期 0050，"
         f"判定：{H20} 日與 {H60} 日超額皆 > 0 且 {H20} 日 t 值 ≥ {cfg['valid_rule']['min_t']} 為仍有效。", "",
         f"| 因子 | 判定 | {H20}日報酬 | 勝率 | 最大跌幅 | {H60}日報酬 | 勝率 | 最大跌幅 | {H20}日超額 | 勝過0050 | t |",
         "|---|---|---|---|---|---|---|---|---|---|---|"]

    def line(r, per):
        a, b = r[per][H20], r[per][H60]
        if not a.get("n"):
            return f"| {r['label']} | 資料不足 |" + " |" * 9
        return (f"| {r['label']} | {r['verdict'] if per == 'val' else ''} | {a['ret']} | {a['win']}% | {a['mdd']}% | "
                f"{b['ret']} | {b['win']}% | {b['mdd']}% | {a['excess']} | {a['beat']}% | {a['t']} |")
    bench = rows[0]["val"] if rows else None
    for r in rows:
        L.append(line(r, "val"))
    if bench and bench[H20].get("n"):
        L.append(f"| 0050 | 基準 | {bench[H20]['b_ret']} | {bench[H20]['b_win']}% | {bench[H20]['b_mdd']}% | "
                 f"{bench[H60]['b_ret']} | {bench[H60]['b_win']}% | {bench[H60]['b_mdd']}% | 0 | – | – |")
    L += ["", "## 找參數期（前 7 年）", "",
          f"| 因子 | {H20}日報酬 | 勝率 | 最大跌幅 | {H60}日報酬 | 勝率 | 最大跌幅 | {H20}日超額 | 勝過0050 | t |",
          "|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        L.append(line(r, "train").replace(" |  | ", " | ", 1))
    tb = rows[0]["train"] if rows else None
    if tb and tb[H20].get("n"):
        L.append(f"| 0050 | {tb[H20]['b_ret']} | {tb[H20]['b_win']}% | {tb[H20]['b_mdd']}% | "
                 f"{tb[H60]['b_ret']} | {tb[H60]['b_win']}% | {tb[H60]['b_mdd']}% | 0 | – | – |")
    L += ["", "## 選定參數", ""] + [f"- {r['label']}：{describe(r['spec'], r['n'])}" for r in rows]
    L += ["", f"## 附錄：全部 {len(res)} 組（找參數期，依目標值排序前 40）", "",
          f"| 設定 | 目標值 | {H20}日超額 | {H60}日超額 | 樣本 |", "|---|---|---|---|---|"]
    for x in sorted(res, key=lambda x: -x["obj"])[:40]:
        L.append(f"| {describe(x['spec'], x['n'])} | {x['obj']} | {x['s20'].get('excess')} | {x['s60'].get('excess')} | "
                 f"{x['s20'].get('n')} |")
    L += ["", "註：月營收與季報取自公開資訊觀測站彙總表，為最新（可能經更正）數字；ROE＝近四季歸屬母公司淨利／平均權益。"
          "外資持股比例上櫃部分取櫃買「僑外資持股比例排行表」。"]
    return "\n".join(L)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--relock", action="store_true")
    a = ap.parse_args(argv)
    cfg = store.params("factor")
    if not cfg:
        sys.exit("缺私人 repo params/factor.json")
    p = P.load(store.root())
    ds = p.dates
    i0 = int(ds.searchsorted(pd.Timestamp(cfg["start"])))
    split_i = int(ds.searchsorted(pd.Timestamp(cfg["split"])))
    i1 = len(ds) - 1
    best, res, tested = tune(p, cfg, split_i, i0)
    audit = lock_and_log(cfg, tested, a.relock)
    audit["codes"] = int((p.last >= 0).sum()) - 1
    audit["delisted"] = int(((p.last >= i0) & (p.last < len(ds) - 6)).sum())
    audit["tested"] = tested
    rows = []
    order = list(cfg["grid"]) + list(cfg["combos"])
    for label in order:
        if label not in best:
            continue
        b = best[label]
        tr = evaluate(truncate(p, split_i), cfg, label, b, i0, split_i - 1)
        va = evaluate(p, cfg, label, b, split_i, i1)
        rows.append({"label": NAMES.get(label, label), "key": label, "spec": b["spec"], "n": b["n"],
                     "train": tr, "val": va, "verdict": verdict(va, cfg)})
    meta = {"generated": datetime.now(TZ).strftime("%Y-%m-%d %H:%M"), "start": str(ds[i0].date()),
            "split": str(ds[split_i].date()), "split_prev": str(ds[split_i - 1].date()), "end": str(ds[i1].date())}
    md = report(meta, rows, cfg, audit, res)
    # 放子資料夾：backtest/*-report.json 是其他回測在用的檔名規則
    (store.root() / "backtest" / "factor").mkdir(parents=True, exist_ok=True)
    (store.root() / "backtest" / "factor" / "report.md").write_text(md, "utf-8")
    store.write_json("backtest/factor/report.json", {"meta": meta, "audit": audit, "rows": rows,
                                                    "trials": sorted(res, key=lambda x: -x["obj"])})
    store.write_json("factor/selected.json", {"meta": meta, "selected": [
        {"key": r["key"], "label": r["label"], "spec": r["spec"], "n": r["n"], "verdict": r["verdict"],
         "expect": {str(h): r["val"][h] for h in cfg["horizons"]}} for r in rows]})
    from ..data.store import col, firestore
    db = firestore()
    if db is not None:  # App「因子回測」頁
        db.collection(col("backtest")).document("factor").set(json.loads(json.dumps({
            "meta": meta, "tested": tested, "total_tested": audit["total_tested"], "views": audit["runs"],
            "rows": [{"label": r["label"], "verdict": r["verdict"], "desc": describe(r["spec"], r["n"]),
                      "val": {str(h): r["val"][h] for h in cfg["horizons"]},
                      "train": {str(h): r["train"][h] for h in cfg["horizons"]}} for r in rows]}, default=str)))
    print(f"完成：{len(rows)} 個因子／組合，測試 {tested} 組參數。報告在私人 repo backtest/factor/report.md")


if __name__ == "__main__":
    main()
