"""每日盤後（接在資料抓取後）：模組2 短線名單 → 模組7 模擬交易 → App 圖表資料 → 盤後摘要。
python -m twalert.signals.run [--date YYYYMMDD] [--no-push]"""
from __future__ import annotations
import argparse
import os
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

import pandas as pd

from .. import history as H
from ..data import store
from ..notify.push import send
from . import panel as P
from . import score as S
from . import sp500_filter

TZ = ZoneInfo("Asia/Taipei")


def health_ok(ymd: str) -> bool | None:
    for h in reversed(store.load_health()):
        if h["date"] == ymd:
            return bool(h.get("data_ok"))
    return None


def to_items(df: pd.DataFrame, p: P.Panel, ind: dict, cfg: dict, n: int | None) -> list[dict]:
    from . import themes as T
    keys = list(cfg["features"])
    shown = keys + ["value20", "fcost"] + [k for k in S.B_KEYS if k not in keys]
    out = []
    for code, r in (df if n is None else df.head(n)).iterrows():
        out.append({"code": code, "name": p.names.get(code, ""), "industry": ind.get(code, ""),
                    "market": p.mkt.get(code, ""), "close": None if pd.isna(r["close"]) else float(r["close"]),
                    "score": float(r["score"]), "side": "buy",
                    "features": {k: (None if pd.isna(r[k]) else round(float(r[k]), 3))
                                 for k in shown if k in r},
                    "details": S.details(r, keys), "notes": [], "themes": T.tags(code)})
    return out


def us_codes() -> set[str]:
    return set((H.params("us_etf") or {}).get("codes", {}))


def build_lists(ymd: str, cfg: dict, full: bool = False) -> dict:
    """full=True：另回傳全市場排名（C1 探索頁），存在 out["_ranked"]、out["_panel"]。"""
    from ..bfactor import market as M
    from ..bfactor import matrices as X
    days = P.trading_days(ymd, 60)
    p = P.build(days)
    ind = P.industries(ymd)
    extra = {"big_chg": X.big_chg_latest(ymd)}
    ranked = S.rank(p, cfg, -1, P.revenue_yoy(ymd), extra=extra)
    us = us_codes()
    ranked["etf"] = ranked["etf"][~ranked["etf"].index.isin(list(us))]  # C3：美股 ETF 獨立分類，不與台股 ETF 混排
    n = cfg.get("n", {})
    stocks = to_items(ranked["stock"], p, ind, cfg["stock"], n.get("stock", 10))
    etfs = to_items(ranked["etf"], p, ind, cfg["etf"], n.get("etf", 10))
    light = M.today(ymd, p)
    M.apply(stocks + etfs, light)
    _, sp = H.latest("sp500", ymd)
    chg = sp500_filter.last_night_change(sp)
    tiers = sp500_filter.load_tiers()
    sp500_filter.apply(stocks + etfs, chg, tiers)
    for lst in (stocks, etfs):
        lst.sort(key=lambda x: -x["score"])
    thr = cfg.get("push_threshold")
    st = ranked["stock"]
    rf = st[st.get("rev_fbuy", pd.Series(0, index=st.index)).fillna(0) > 0].sort_values("rev_fbuy", ascending=False) \
        if "rev_fbuy" in st else st.iloc[:0]
    out = {"date": ymd, "data_ok": True, "generated_at": datetime.now(TZ).isoformat(timespec="seconds"),
           "sp500_chg": chg, "sp500_filter": bool(tiers), "push_threshold": thr,
           "stocks": stocks, "etfs": etfs, "sectors": S.sectors(p, ind)[:40],
           "screens": {"rev_fbuy": [{"code": c, "name": p.names.get(c, ""), "rev_yoy": round(float(r["rev_yoy"]), 1),
                                     "score": float(r["score"])} for c, r in rf.head(20).iterrows()]},
           "market": {"fx": None if pd.isna(p.fx.iloc[-1]) else float(p.fx.iloc[-1]),
                      "fut_oi": None if pd.isna(p.fut_oi.iloc[-1]) else float(p.fut_oi.iloc[-1]), "light": light}}
    if full:
        out["_ranked"], out["_panel"], out["_ind"] = ranked, p, ind
    return out


def publish(out: dict) -> None:
    out = {k: v for k, v in out.items() if not k.startswith("_")}
    H.write_json(f"signals/short/{out['date']}.json", out)
    H.write_json("signals/short/latest.json", out)
    db = store.firestore()
    if db is not None:
        db.collection(store.col("lists")).document("short").set(out)
        db.collection(store.col("short_hist")).document(out["date"]).set(out)


def export_series(codes: list[str], ymd: str, days: int = 1250) -> int:
    """App 圖表與「籌碼」分頁：名單／持股標的的每日收盤、外資/投信買賣超（張）、融資餘額（張）、借券賣出餘額（張），
    以及集保 400 張以上大戶持股比例（週）。最多約 5 年；一檔一份文件（只寫名單內標的）。"""
    from ..bfactor import matrices as X
    db = store.firestore()
    ds = P.trading_days(ymd, days)
    want = set(codes)
    ser = {c: [] for c in codes}
    for d in ds:
        rows: dict[str, dict] = {}
        for src in ("twse_insti", "tpex_insti"):
            for r in H.load(src, d):
                c = P.code_of(r)
                if c in want:
                    f = P._first(r, "外陸資買賣超股數(不含外資自營商)", "買賣超股數")
                    t = P._first(r, "投信買賣超股數")
                    rows.setdefault(c, {})["f"] = None if f is None else round(f / 1000)
                    rows[c]["t"] = None if t is None else round(t / 1000)
        for c, v in X.margin_day(d).items():
            if c in want:
                rows.setdefault(c, {})["m"] = v
        for src in ("twse_sbl", "tpex_sbl"):
            for r in H.load(src, d):
                c = P.code_of(r)
                if c in want and (v := P._first(r, "當日餘額")) is not None:
                    rows.setdefault(c, {})["s"] = round(v / 1000)
        for c, v in rows.items():
            ser[c].append({"d": d, **v})
    big = X.tdcc_weeks(ymd)
    if db is None:
        return 0
    for c, s in ser.items():
        b = [] if big.empty or c not in big else [{"d": k, "v": round(float(v), 2)} for k, v in big[c].dropna().items()][-260:]
        db.collection(store.col("stock")).document(c).set({"code": c, "updated": ymd, "flows": s, "big": b})
    return len(ser)


def summary_lines(out: dict, pushed: set[str] | None = None) -> list[str]:
    """C6 盤後摘要：只列高分（≥ params/notify.json min_score）；盤中已通知的同一檔合併標示，不重複推。"""
    hi = (H.params("notify") or {}).get("min_score", 0)
    pushed = pushed or set()
    L = [f"資料日：{out['date']}"]
    lt = (out.get("market") or {}).get("light")
    if lt:
        L.append(f"大盤燈號：{lt['label']}｜" + "；".join(v["text"] for v in lt["parts"].values()) +
                 ("" if lt.get("valid") else "（燈號回測未達標，僅供參考）"))
    if out.get("sp500_chg") is not None:
        L.append(f"前晚標普 500：{out['sp500_chg']:+.2f}%")
    for lab, key in (("個股", "stocks"), ("ETF", "etfs")):
        hs = [x for x in out[key] if x["score"] >= hi][:5]
        if hs:
            L.append(f"【{lab}高分】")
            L += [f"{x['code']} {x['name']}　{x['score']:.0f} 分｜{'、'.join(x['details'][:2])}"
                  + ("（盤中已通知）" if x["code"] in pushed else "") for x in hs]
    if not any(x["score"] >= hi for x in out["stocks"] + out["etfs"]):
        L.append("今日無高分訊號（完整名單見 App）")
    sec = out.get("sectors") or []
    if sec:
        L.append("【外資產業流向（近5日，億）】")
        L.append("流入：" + "、".join(f"{s['industry']} {s['net_5d']:+.0f}" for s in sec[:3]))
        L.append("流出：" + "、".join(f"{s['industry']} {s['net_5d']:+.0f}" for s in sec[-3:][::-1]))
    if any(x.get("sp500_ref") for x in out["stocks"] + out["etfs"]):
        L.append("⚠️ 標普 500 參考：前晚美股大跌，買進分數已打折")
    return L


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date")
    ap.add_argument("--no-push", action="store_true")
    a = ap.parse_args(argv)
    ymd = a.date or (H.dates("twse_price") or [None])[-1]
    if not ymd:
        print("沒有收盤資料，結束")
        return 0
    ok = health_ok(ymd)
    if ok is False:
        out = {"date": ymd, "data_ok": False, "stocks": [], "etfs": [], "sectors": []}
        db = store.firestore()
        if db is not None:
            db.collection(store.col("lists")).document("short").set(out, merge=True)
        print(f"{ymd} data_ok=False，不產生名單")
        return 0
    cfg = H.params("scoring")
    if cfg is None:
        send("alert", "⚠️ 缺少評分參數", ["私人 repo params/scoring.json 不存在，今日不產生名單"])
        return 1
    out = build_lists(ymd, cfg, full=True)
    publish(out)
    print(f"名單：個股 {len(out['stocks'])}、ETF {len(out['etfs'])}、產業 {len(out['sectors'])}")
    from . import explore, us_etf
    for label, fn in (("全市場評分／題材排行", lambda: explore.build(out, cfg)),
                      ("美股 ETF", lambda: us_etf.build(ymd))):
        try:
            r = fn()
            if label == "美股 ETF" and r and (db := store.firestore()) is not None:
                db.collection(store.col("lists")).document("us_etf").set(r)
            print(f"{label}：完成")
        except Exception as e:  # noqa: BLE001
            import traceback
            traceback.print_exc()
            print(f"[{label}] 失敗：{str(e)[:160]}")
    from ..accounts import run as acc
    try:
        accs = acc.daily(ymd, out)
    except Exception as e:  # noqa: BLE001  帳戶失敗不影響名單與摘要
        import traceback
        traceback.print_exc()
        accs = {"msgs": [f"⚠️ 虛擬帳戶更新失敗：{str(e)[:120]}"], "report": None}
    codes = [x["code"] for x in out["stocks"] + out["etfs"]] + \
        [p["code"] for d in (accs.get("docs") or {}).values() for p in d.get("positions", [])]
    try:
        print(f"圖表資料：{export_series(list(dict.fromkeys(codes)), ymd)} 檔")
    except Exception as e:
        print(f"[series] 失敗：{e}")
    if not a.no_push:
        pushed = {x["code"] for x in acc.intraday_fills(ymd)}
        lines = summary_lines(out, pushed) + (acc.summary_lines(accs) or accs.get("msgs", []))
        send("postmarket", f"📊 盤後摘要 {ymd[:4]}-{ymd[4:6]}-{ymd[6:]}", lines)
    if p := os.getenv("GITHUB_STEP_SUMMARY"):
        with open(p, "a", encoding="utf-8") as f:
            f.write(f"\n## 盤後名單 {ymd}\n個股 {len(out['stocks'])} 檔、ETF {len(out['etfs'])} 檔（明細在私人 repo）\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
