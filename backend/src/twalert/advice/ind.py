"""建議價位共用指標：ATR、均線、近期低點、歷史百分位、交易統計。"""
from __future__ import annotations
import numpy as np
import pandas as pd


def atr(high: pd.DataFrame, low: pd.DataFrame, close: pd.DataFrame, n: int) -> pd.DataFrame:
    """真實波幅 n 日平均（日期 × 代號）。缺高低價時以收盤代替。"""
    h, l = high.fillna(close), low.fillna(close)
    pc = close.shift(1)
    tr = pd.concat([h - l, (h - pc).abs(), (l - pc).abs()]).groupby(level=0, sort=False).max()
    return tr.reindex(close.index).rolling(n, min_periods=max(2, n // 2)).mean()


def pct_rank(hist: pd.Series, x: float) -> float | None:
    """x 在歷史值中的百分位（0–100）。"""
    h = hist.dropna()
    if h.empty or x is None or pd.isna(x):
        return None
    return round(float((h < x).mean() * 100 + (h == x).mean() * 50), 1)


def trade_stats(rets: list[float] | np.ndarray) -> dict:
    """勝率、平均報酬、風險報酬比（平均獲利 ÷ 平均虧損絕對值）、期望值。報酬單位 %。"""
    x = np.asarray([r for r in rets if r is not None and not np.isnan(r)], dtype=float)
    if not len(x):
        return {"n": 0}
    w, l = x[x > 0], x[x <= 0]
    rr = float(w.mean() / -l.mean()) if len(w) and len(l) and l.mean() < 0 else None
    return {"n": int(len(x)), "win_rate": round(float((x > 0).mean() * 100), 1), "avg_ret": round(float(x.mean()), 2),
            "rr": None if rr is None else round(rr, 2), "avg_win": round(float(w.mean()), 2) if len(w) else None,
            "avg_loss": round(float(l.mean()), 2) if len(l) else None}


def xirr(flows: list[tuple[pd.Timestamp, float]]) -> float | None:
    """現金流年化報酬（投入為負、期末市值為正），二分法。"""
    if len(flows) < 2 or not any(v > 0 for _, v in flows) or not any(v < 0 for _, v in flows):
        return None
    t0 = flows[0][0]
    ts = np.array([(pd.Timestamp(d) - pd.Timestamp(t0)).days / 365.25 for d, _ in flows])
    v = np.array([x for _, x in flows])
    f = lambda r: float((v / (1 + r) ** ts).sum())
    lo, hi = -0.99, 10.0
    if f(lo) * f(hi) > 0:
        return None
    for _ in range(100):
        mid = (lo + hi) / 2
        (lo, hi) = (mid, hi) if f(lo) * f(mid) > 0 else (lo, mid)
    return round(mid * 100, 2)


def max_dd(nav: pd.Series) -> float | None:
    nav = nav.dropna()
    return round(float((nav / nav.cummax() - 1).min() * 100), 2) if len(nav) else None
