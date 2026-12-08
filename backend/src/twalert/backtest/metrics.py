"""共用績效指標。"""
from __future__ import annotations
import pandas as pd


def summarize(nav: pd.Series, base: float | None = None) -> dict:
    """base：期初投入金額（含首筆交易成本前）；預設為 nav 第一筆。"""
    nav = nav.dropna()
    base = nav.iloc[0] if base is None else base
    years = max((pd.Timestamp(nav.index[-1]) - pd.Timestamp(nav.index[0])).days / 365.25, 1e-9)
    total = nav.iloc[-1] / base - 1
    peak = nav.cummax().clip(lower=base)
    dd = nav / peak - 1
    trough = dd.idxmin()
    top = nav.loc[:trough].idxmax()
    return {
        "start": str(nav.index[0]), "end": str(nav.index[-1]),
        "total_return": round(total * 100, 2),
        "cagr": round(((1 + total) ** (1 / years) - 1) * 100, 2),
        "max_drawdown": round(dd.min() * 100, 2),
        "mdd_peak": str(top), "mdd_trough": str(trough),
    }
