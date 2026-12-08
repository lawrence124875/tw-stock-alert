"""指數趨勢法：大盤收盤站上 N 日均線 → 持有 ETF，跌破 → 現金；對比買進持有。
只用盤後資料：第 t 日收盤判斷，第 t+1 日收盤成交（避免偷看）。"""
from __future__ import annotations
import pandas as pd

from ..config import FEE_RATE, TAX_ETF
from .metrics import summarize


def run(index: pd.Series, etf: pd.Series, ma: int, start=None, cash_rate: float = 0.0) -> dict:
    df = pd.DataFrame({"idx": index, "etf": etf}).dropna()
    df["ma"] = df["idx"].rolling(ma).mean()
    df = df.dropna()
    if start is not None:
        df = df[df.index >= start]
    sig = (df["idx"] > df["ma"]).astype(int)
    pos = sig.shift(1).fillna(0)          # t 日訊號 → t+1 收盤成交，t+2 起承擔報酬
    ret = df["etf"].pct_change().fillna(0)
    daily_cash = (1 + cash_rate) ** (1 / 252) - 1
    held = pos.shift(1).fillna(0)          # 當日報酬歸屬：前一日收盤時的持倉
    r = held * ret + (1 - held) * daily_cash
    chg = pos.diff().fillna(pos.iloc[0])
    cost = chg.clip(lower=0) * FEE_RATE + (-chg.clip(upper=0)) * (FEE_RATE + TAX_ETF)
    nav = (1 + r).cumprod() * (1 - cost).cumprod()
    out = summarize(nav, 1.0)
    ins = [str(d) for d in chg.index[chg > 0]]
    outs = [str(d) for d in chg.index[chg < 0]]
    out.update(ma=ma, entries=len(ins), exits=len(outs), in_market_pct=round(held.mean() * 100, 1),
               trades=[{"date": d, "action": "買進"} for d in ins] + [{"date": d, "action": "轉現金"} for d in outs])
    out["trades"].sort(key=lambda t: t["date"])
    bh_nav = df["etf"] / df["etf"].iloc[0] * (1 - FEE_RATE)
    bench = summarize(bh_nav, 1.0)
    bench.update(entries=1, exits=0)
    return {"trend": out, "buy_hold": bench}
