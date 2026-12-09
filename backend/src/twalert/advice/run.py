"""建議價位排程入口（結果只寫私人 repo advice/ 與 Firestore twsa_advice；公開日誌不印績效）。
python -m twalert.advice.run short      # 每日：今日短線名單建議價位（用每週回測快取的統計）
python -m twalert.advice.run short-bt   # 每週：短線回測＋ATR 倍數／天數比較
python -m twalert.advice.run long       # 每週：長線個股／ETF 建議＋回測"""
from __future__ import annotations
import argparse
import sys
from datetime import date, timedelta

import pandas as pd

from .. import history as H
from ..data import store
from ..signals import panel as P
from . import long_plan as L
from . import short as S
from . import valuation as V

WARMUP = 30


def cfg_all() -> dict:
    a = H.params("advice")
    if a is None:
        raise SystemExit("::error::缺少私人 repo params/advice.json")
    return a


def clean(obj):
    """numpy 型別 → 原生型別（Firestore 不收 numpy.bool_ 等）。"""
    import json

    import numpy as np
    conv = lambda o: o.item() if isinstance(o, np.generic) else str(o)
    return json.loads(json.dumps(obj, default=conv))


def fs_set(doc: str, obj: dict) -> None:
    obj = clean(obj)
    db = store.firestore()
    if db is not None:
        db.collection(store.col("advice")).document(doc).set(obj)


def short_bt(end: str) -> dict:
    cfg, q = H.params("scoring"), cfg_all()["short"]
    ds = H.dates("twse_price", end)[-(q["bt_years"] * 245 + WARMUP):]
    p = P.build(ds)
    r = S.backtest(p, cfg, q, WARMUP)
    r["end"], r["params"] = end, S.params_public(q)
    r = clean(r)
    H.write_json("advice/short_bt.json", r)
    (H.root() / "advice" / "short_bt.md").write_text(short_md(r), "utf-8")
    print(f"短線回測完成：{r['signals']} 個訊號、{len(r['grid'])} 組參數（結果在私人 repo advice/short_bt.md）")
    return r


def short_md(r: dict) -> str:
    f = lambda s: f"{s.get('n')} | {s.get('win_rate')}% | {s.get('avg_ret')}% | {s.get('rr')}"
    L_ = [f"# 短線建議價位回測 {r['from']}–{r['to']}", "", f"訊號 {r['signals']} 個；後段驗證自 {r['valid_from']}", "",
          "| " + " | ".join(r["grid_keys"]) + " | 筆數 | 勝率 | 平均報酬 | 風險報酬比 | 後段筆數 | 後段勝率 | 後段平均 | 後段風報比 |",
          "|" + "---|" * (len(r["grid_keys"]) + 8)]
    for g in sorted(r["grid"], key=lambda g: -(g["all"].get("avg_ret") or -99)):
        L_.append("| " + " | ".join(str(g[k]) for k in r["grid_keys"]) + f" | {f(g['all'])} | {f(g['valid'])} |")
    b = r["base"]
    L_ += ["", "## 目前參數：依出場原因", "", "| 原因 | 筆數 | 勝率 | 平均 | 風報比 |", "|---|---|---|---|---|"]
    L_ += [f"| {k} | {f(v)} |" for k, v in b["by_exit"].items()]
    L_ += ["", "## 目前參數：依分數級距", "", "| 級距 | 筆數 | 勝率 | 平均 | 風報比 |", "|---|---|---|---|---|"]
    L_ += [f"| {k} | {f(v)} |" for k, v in b["by_bucket"].items()]
    return "\n".join(L_) + "\n"


def short_account() -> dict | None:
    """C5 用：短線虛擬帳戶目前淨值與各產業持股金額。"""
    st = H.read_json("paper/accounts/short.json")
    acfg = (H.params("accounts") or {}).get("short") or {}
    if not st:
        return {"equity": acfg["capital"], "max_weight": acfg.get("max_weight", 1), "by_industry": {}} if acfg else None
    b = st["sim"]
    eq = b["cash"] + sum(x["qty"] * x["last"] for x in b["positions"])
    ind: dict[str, float] = {}
    for x in b["positions"]:
        ind[x.get("industry", "")] = ind.get(x.get("industry", ""), 0) + x["qty"] * x["last"]
    return {"equity": eq, "max_weight": acfg.get("max_weight", 1), "by_industry": ind}


def short_today(ymd: str | None) -> dict:
    q = cfg_all()["short"]
    lst = H.read_json("signals/short/latest.json") or {}
    ymd = ymd or lst.get("date") or H.dates("twse_price")[-1]
    bt = H.read_json("advice/short_bt.json")
    span = max([q["atr_days"], q["low_days"], q["ma_days"], *q.get("grid", {}).get("atr_days", []),
                *q.get("grid", {}).get("low_days", [])]) * 2 + 5
    p = P.build(P.trading_days(ymd, span))
    items = S.today(lst.get("stocks", []) + lst.get("etfs", []), p, q, bt, short_account())
    out = {"date": ymd, "params": S.params_public(q), "items": items,
           "bt": None if not bt else {k: bt[k] for k in ("from", "to", "valid_from", "signals", "grid_keys", "grid", "end")}
           | {"base": {k: bt["base"][k] for k in ("all", "by_kind", "by_bucket", "by_exit")}}}
    out = clean(out)
    H.write_json("advice/short/latest.json", out)
    fs_set("short", out)
    print(f"短線建議價位：{len(items)} 檔")
    return out


def _px(code: str, mkt: str, years: int) -> pd.Series | None:
    from .. import yahoo
    try:
        df = yahoo.daily(f"{code}.TW" if mkt == "上市" else f"{code}.TWO", date.today() - timedelta(days=int(365.25 * years) + 30))
        s = df["adj"]
        s.index = pd.to_datetime(s.index)
        return s if len(s) > 60 else None
    except Exception as e:
        print(f"[long] {code} 價格失敗：{str(e)[:60]}")
        return None


def long_run(ymd: str | None) -> dict:
    A = cfg_all()
    qs, qe = A["long_stock"], A["long_etf"]
    ymd = ymd or H.dates("twse_price")[-1]
    p = P.build(P.trading_days(ymd, 20))
    close = p["close"].iloc[-1]
    value = (p["vol"] * p["close"]).mean()
    ll = H.read_json("signals/long/latest.json") or {}
    val = V.monthly()
    roe, roe_src = V.roe_quarterly(val)
    rev, rev_src = V.revenue_yoy()
    pe, yl = val["pe"], val["yield"]
    # 個股回測宇宙：長期名單＋估值歷史夠長且成交值前 universe_n（存活者偏差：用今日仍上市者）
    need = qs["min_hist_years"] * 12
    has = [c for c in pe.columns if P.is_stock(c) and pe[c].notna().sum() + 0 >= need] if not pe.empty else []
    uni = list(dict.fromkeys([x["code"] for x in ll.get("stocks", [])] +
                             list(value.reindex(has).dropna().sort_values(ascending=False).index[:qs["universe_n"]])))
    yrs = max(qs.get("grid", {}).get("years", [qs["years"]]) + [qs["years"]]) + qs["bt_years"]
    pxs = {c: _px(c, p.mkt.get(c, "上市"), yrs) for c in uni}
    col = lambda df, c: df[c] if c in df else pd.Series(dtype=float)
    sgrid = []
    own_s = {}
    for qq in L.grid_combos(qs, L.STOCK_GRID):
        rs = {c: L.sim_stock(s, col(pe, c), col(yl, c), col(roe, c), col(rev, c), qq) for c, s in pxs.items() if s is not None}
        sgrid.append({**{k: qq[k] for k in L.STOCK_GRID}, **L.agg(list(rs.values()))})
        if all(qq[k] == qs[k] for k in L.STOCK_GRID):
            own_s = rs
    if not own_s:
        own_s = {c: L.sim_stock(s, col(pe, c), col(yl, c), col(roe, c), col(rev, c), qs) for c, s in pxs.items() if s is not None}
    t = pd.Timestamp(ymd)
    stocks = []
    for x in ll.get("stocks", []):
        c = x["code"]
        st = L.val_state(t, col(pe, c), col(yl, c), col(roe, c), col(rev, c), qs)
        stocks.append(L.stock_plan(c, x.get("name", ""), x.get("close") or float(close.get(c, 0)), pxs.get(c), st,
                                   col(pe, c).dropna(), col(yl, c).dropna(), qs, own_s.get(c)))
    ecodes = list(dict.fromkeys([x["code"] for x in ll.get("etfs", [])] + qe["etf_universe"]))
    epx = {c: _px(c, p.mkt.get(c, "上市"), qe["bt_years"]) for c in ecodes}
    egrid, own_e = [], {}
    for qq in L.grid_combos(qe, L.ETF_GRID):
        row = {k: qq[k] for k in L.ETF_GRID}
        for v in ("dca", "dip", "ma"):
            rs = {c: L.sim_etf(s, qq, v) for c, s in epx.items() if s is not None}
            row[v] = L.agg(list(rs.values()))
            if all(qq[k] == qe[k] for k in L.ETF_GRID):
                for c, r in rs.items():
                    own_e.setdefault(c, {})[v] = r
        egrid.append(row)
    names = {**p.names, **{x["code"]: x.get("name", "") for x in ll.get("etfs", [])}}
    etfs = [L.etf_plan(c, names.get(c, ""), float(close.get(c)), epx[c], qe, own_e.get(c))
            for c in ecodes if epx.get(c) is not None and pd.notna(close.get(c))]
    pub = lambda q: {k: v for k, v in q.items() if k not in ("universe_n", "etf_universe")}
    out = {"date": ymd, "sources": {"roe": roe_src, "revenue": rev_src,
                                    "valuation_months": int(len(pe.index)) if not pe.empty else 0},
           "params": {"stock": pub(qs), "etf": pub(qe)}, "stocks": stocks, "etfs": etfs,
           "bt": {"stock": {"universe": len(own_s), "grid_keys": list(L.STOCK_GRID), "grid": sgrid,
                            "note": "宇宙為今日仍上市者（有存活者偏差）"},
                  "etf": {"universe": len(own_e), "grid_keys": list(L.ETF_GRID), "grid": egrid}}}
    out = clean(out)
    H.write_json("advice/long.json", out)
    fs_set("long", out)
    print(f"長線建議：個股 {len(stocks)}、ETF {len(etfs)}；回測宇宙 個股 {len(own_s)}、ETF {len(own_e)}")
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=["short", "short-bt", "long"])
    ap.add_argument("--date")
    a = ap.parse_args(argv)
    if a.what == "short-bt":
        short_bt(a.date or H.dates("twse_price")[-1])
    elif a.what == "short":
        short_today(a.date)
    else:
        long_run(a.date)
    return 0


if __name__ == "__main__":
    sys.exit(main())
