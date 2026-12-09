"""C3 美股 ETF 獨立分類（不與台股 ETF 混排）＋獨立虛擬帳戶。
評分改用：受益權單位數變化、折溢價（溢價過高警示）、標的指數是否站上長期均線、匯率（新台幣走貶對美元資產有利）。
參數在私人 params/us_etf.json：
{"codes": {"代號": {"name": 名稱, "index": Yahoo 代號}}, "ma": 均線天數, "units_days": 單位數比較天數,
 "premium_warn": 溢價警示%, "features": {"units_chg": [權重, 下限, 上限], "premium": [...], "above_ma": [...], "fx_chg": [...]}}"""
from __future__ import annotations
from datetime import datetime, timedelta

import pandas as pd

from .. import history as H
from ..data.guard import to_num
from . import panel as P
from .score import score as calc

LABEL = {"units_chg": ("受益權單位數變化", "{:+.2f}%"), "premium": ("折溢價", "{:+.2f}%"),
         "above_ma": ("標的指數距長期均線", "{:+.1f}%"), "fx_chg": ("新台幣近20日貶值", "{:+.2f}%")}


def nav_today(ymd: str) -> dict[str, dict]:
    _, rows = H.latest("etf_nav", ymd)
    return {str(r.get("代號")): r for r in rows}


def index_gap(sym: str, ymd: str, ma: int) -> float | None:
    from ..yahoo import daily
    d = datetime.strptime(ymd, "%Y%m%d").date()
    try:
        s = daily(sym, d - timedelta(days=int(ma * 1.6) + 20), d)["close"]
    except Exception as e:  # noqa: BLE001
        print(f"[us_etf] {sym} 失敗：{str(e)[:80]}")
        return None
    s = s[s.index < d]
    if len(s) < ma:
        return None
    return float((s.iloc[-1] / s.iloc[-ma:].mean() - 1) * 100)


def build(ymd: str, p: P.Panel | None = None) -> dict | None:
    cfg = H.params("us_etf")
    if not cfg:
        return None
    k = cfg.get("units_days", 20)
    p = p or P.build(P.trading_days(ymd, k + 5))
    nav = nav_today(ymd)
    units = p["units"].ffill() if not p["units"].empty else pd.DataFrame()
    fx = p.fx.dropna() if p.fx is not None else pd.Series(dtype=float)
    fx_chg = float((fx.iloc[-1] / fx.iloc[max(0, len(fx) - 21)] - 1) * 100) if len(fx) > 5 else None
    rows, gaps = {}, {}
    for code, meta in cfg["codes"].items():
        f = {}
        if code in units and len(units) > k and pd.notna(units[code].iloc[-1]) and pd.notna(units[code].iloc[-1 - k]):
            f["units_chg"] = float((units[code].iloc[-1] / units[code].iloc[-1 - k] - 1) * 100)
        n = nav.get(code) or {}
        if "units_chg" not in f:  # 上市 ETF 單位數：用每日存檔的 ETF 淨值資料（etf_nav「單位數」）往前比
            ds = H.dates("etf_nav", ymd)
            if len(ds) > k:
                old = {str(r.get("代號")): r for r in H.load("etf_nav", ds[-1 - k])}.get(code) or {}
                u1, u0 = to_num(n.get("單位數")), to_num(old.get("單位數"))
                if u1 and u0:
                    f["units_chg"] = (u1 / u0 - 1) * 100
        if (pr := to_num(n.get("折溢價%"))) is not None:
            f["premium"] = pr
        sym = meta.get("index")
        if sym not in gaps:
            gaps[sym] = index_gap(sym, ymd, cfg.get("ma", 200)) if sym else None
        if gaps[sym] is not None:
            f["above_ma"] = gaps[sym]
        if fx_chg is not None:
            f["fx_chg"] = fx_chg
        f["close"] = p["close"][code].iloc[-1] if code in p["close"] else None
        rows[code] = f
    df = pd.DataFrame(rows).T
    sc = calc(df, {"features": cfg["features"], "missing": cfg.get("missing")}, valid={})
    items = []
    for code, r in df.iterrows():
        meta = cfg["codes"][code]
        det = [f"{LABEL[x][0]} {LABEL[x][1].format(r[x])}" for x in LABEL if x in r and pd.notna(r[x])]
        warn = "premium" in r and pd.notna(r["premium"]) and r["premium"] >= cfg.get("premium_warn", 1e9)
        items.append({"code": code, "name": meta.get("name") or p.names.get(code, ""), "index": meta.get("index"),
                      "score": None if pd.isna(sc.get(code)) else float(sc[code]),
                      "close": None if r.get("close") is None or pd.isna(r.get("close")) else float(r["close"]),
                      "features": {x: (None if x not in r or pd.isna(r[x]) else round(float(r[x]), 3)) for x in LABEL},
                      "details": det, "warn": f"溢價 {r['premium']:.2f}% 過高，避免追價" if warn else None})
    items = [x for x in items if x["score"] is not None]
    items.sort(key=lambda x: -x["score"])
    out = {"date": ymd, "items": items}
    H.write_json("signals/us_etf/latest.json", out)
    return out
