"""標普過濾檢驗：前一晚標普 500 跌幅分組，看台股當日收盤買進 0050 後 N 日的勝率、平均報酬與期間最大跌幅。
用來判斷「大跌隔天買進分數打折」是否合理、級距是否要調整。"""
from __future__ import annotations
import pandas as pd


def tag(tw_index, sp_close: pd.Series) -> pd.Series:
    """每個台股交易日對應「前一晚」（美股日期 < 台股日期）的標普漲跌幅 %。"""
    chg = (sp_close.pct_change() * 100).dropna()
    a = pd.DataFrame({"d": pd.to_datetime(list(tw_index))})
    b = pd.DataFrame({"d": pd.to_datetime(list(chg.index)), "chg": chg.values})
    m = pd.merge_asof(a, b, on="d", allow_exact_matches=False)
    return pd.Series(m["chg"].values, index=tw_index)


def run(etf: pd.Series, sp_chg: pd.Series, tiers: list[list[float]], hold: int = 5) -> list[dict]:
    """etf：0050 還原收盤；tiers：[[門檻%, 倍率], ...]。回傳各組統計。"""
    px = etf.values
    rows = []
    groups = [("全部交易日", None)] + [(f"前晚跌 ≥{-th:g}%（×{f:g}）", th) for th, f in sorted(tiers, reverse=True)]
    for name, th in groups:
        fwd, dd = [], []
        for i, c in enumerate(sp_chg.values):
            if i + hold >= len(px) or pd.isna(c) or (th is not None and c > th):
                continue
            path = px[i + 1:i + hold + 1] / px[i] - 1
            fwd.append(path[-1])
            dd.append(min(path.min(), 0))
        if not fwd:
            rows.append({"group": name, "n": 0})
            continue
        s = pd.Series(fwd)
        rows.append({"group": name, "n": len(s), "win_rate": round((s > 0).mean() * 100, 1),
                     "avg_return": round(s.mean() * 100, 2), "avg_max_dd": round(pd.Series(dd).mean() * 100, 2),
                     "worst_dd": round(min(dd) * 100, 2)})
    return rows
