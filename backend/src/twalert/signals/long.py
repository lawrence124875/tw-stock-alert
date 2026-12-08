"""模組3：長期名單（個股、ETF 各 5 檔，每季更新，不做盤中推播）。
評分方式同短線（params/long.json 的 features：[權重, 下限, 上限]）。
個股：外資持股比率變化（可得期間內）、EPS、現金殖利率、累計營收年增、流動性。
ETF：規模（受益權單位×價格）、近 1/3 年還原報酬（Yahoo）。費用率／追蹤誤差無免費結構化來源，暫不計（HANDOFF 待補）。
python -m twalert.signals.long [--date YYYYMMDD]"""
from __future__ import annotations
import argparse
import sys
from datetime import date, timedelta

import pandas as pd

from .. import history as H
from ..data import store
from ..data.guard import to_num
from ..notify.push import send
from . import panel as P
from .score import score

LABELS = {"fhold_chg": ("外資持股比率變化", "{:+.2f} 個百分點"), "eps": ("最近一季 EPS", "{:.2f} 元"),
          "div_yield": ("現金殖利率", "{:.2f}%"), "cum_rev_yoy": ("累計營收年增", "{:.1f}%"),
          "value20": ("20日均成交金額", "{:.1f} 億"), "size": ("規模", "{:,.0f} 億"),
          "ret_1y": ("近1年報酬", "{:+.1f}%"), "ret_3y": ("近3年報酬", "{:+.1f}%")}


def _by_code(rows, key="公司代號"):
    return {str(r.get(key, "")).strip(): r for r in rows}


def stock_features(ymd: str) -> pd.DataFrame:
    days = P.trading_days(ymd, 20)
    p = P.build(days)
    close = p["close"].iloc[-1]
    value20 = (p["vol"] * p["close"]).mean() / 1e8
    hd = H.dates("twse_foreign_hold", ymd)
    fh_now = {P.code_of(r): to_num(r.get("全體外資及陸資持股比率")) for r in H.load("twse_foreign_hold", hd[-1])} if hd else {}
    old = [d for d in hd if d >= f"{int(ymd[:4]) - 1}{ymd[4:]}"]
    fh_old = {P.code_of(r): to_num(r.get("全體外資及陸資持股比率")) for r in H.load("twse_foreign_hold", old[0])} if old else {}
    eps = _by_code(H.latest("twse_eps", ymd)[1])
    div = _by_code(H.latest("twse_dividend", ymd)[1])
    rev = {}
    for s in ("twse_revenue", "tpex_revenue"):
        rev.update(_by_code(H.latest(s, ymd)[1]))
    codes = [c for c in close.dropna().index if P.is_stock(c)]
    rows = []
    for c in codes:
        d = div.get(c, {})
        cash = sum(to_num(v) or 0 for k, v in d.items() if "現金股利" in k and "元/股" in k)
        rows.append({"code": c, "close": close[c], "value20": value20.get(c),
                     "fhold_chg": (fh_now.get(c) - fh_old[c]) if fh_now.get(c) is not None and fh_old.get(c) is not None and len(old) > 1 else None,
                     "eps": to_num(eps.get(c, {}).get("基本每股盈餘(元)")),
                     "div_yield": cash / close[c] * 100 if cash else None,
                     "cum_rev_yoy": to_num(rev.get(c, {}).get("累計營業收入-前期比較增減(%)"))})
    return pd.DataFrame(rows).set_index("code").astype(float), p


def etf_features(ymd: str, top: int = 40) -> tuple[pd.DataFrame, P.Panel]:
    from .. import yahoo
    p = P.build(P.trading_days(ymd, 5))
    close = p["close"].iloc[-1]
    units = p["units"].ffill().iloc[-1] if not p["units"].empty else pd.Series(dtype=float)
    size = (units * close / 1e8).dropna()
    size = size[[P.is_etf(c) and not c.endswith(("L", "R")) for c in size.index]].sort_values(ascending=False)
    rows = []
    for c in size.index[:top]:
        r = {"code": c, "close": close.get(c), "size": size[c], "value20": None}
        try:
            sym = f"{c}.TW" if p.mkt.get(c) == "上市" else f"{c}.TWO"
            px = yahoo.daily(sym, date.today() - timedelta(days=365 * 3 + 10))["adj"]
            if len(px) > 200:
                r["ret_1y"] = (px.iloc[-1] / px[px.index >= date.today() - timedelta(days=365)].iloc[0] - 1) * 100
            if len(px) > 600 and px.index[0] <= date.today() - timedelta(days=365 * 3 - 10):
                r["ret_3y"] = (px.iloc[-1] / px.iloc[0] - 1) * 100
        except Exception as e:
            print(f"[long] {c} Yahoo 失敗：{str(e)[:80]}")
        rows.append(r)
    return pd.DataFrame(rows).set_index("code").astype(float), p


def items(df: pd.DataFrame, p: P.Panel, cfg: dict, n: int) -> list[dict]:
    flt = cfg.get("filters", {})
    for k, v in flt.items():
        col = k.removeprefix("min_")
        if col in df:
            df = df[df[col] >= v]
    df = df.assign(score=score(df, cfg)).dropna(subset=["score"]).sort_values("score", ascending=False)
    out = []
    for c, r in df.head(n).iterrows():
        det = [f"{LABELS[k][0]} {LABELS[k][1].format(r[k])}" for k in cfg["features"] if k in r and pd.notna(r[k])]
        out.append({"code": c, "name": p.names.get(c, ""), "score": float(r["score"]),
                    "close": float(r["close"]) if pd.notna(r["close"]) else None, "details": det})
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date")
    a = ap.parse_args(argv)
    ymd = a.date or H.dates("twse_price")[-1]
    cfg = H.params("long")
    if cfg is None:
        send("alert", "⚠️ 缺少長期名單參數", ["私人 repo params/long.json 不存在"])
        return 1
    sf, sp = stock_features(ymd)
    ef, ep = etf_features(ymd)
    n = cfg.get("n", {})
    out = {"date": ymd, "stocks": items(sf, sp, cfg["stock"], n.get("stock", 5)),
           "etfs": items(ef, ep, cfg["etf"], n.get("etf", 5)),
           "notes": ["ETF 費用率、追蹤誤差尚無免費結構化來源，暫未計分"]}
    H.write_json(f"signals/long/{ymd}.json", out)
    H.write_json("signals/long/latest.json", out)
    db = store.firestore()
    if db is not None:
        db.collection(store.col("lists")).document("long").set(out)
    send("postmarket", f"🗓 長期名單更新 {ymd}",
         ["【個股】"] + [f"{x['code']} {x['name']} {x['score']:.0f} 分" for x in out["stocks"]] +
         ["【ETF】"] + [f"{x['code']} {x['name']} {x['score']:.0f} 分" for x in out["etfs"]])
    return 0


if __name__ == "__main__":
    sys.exit(main())
