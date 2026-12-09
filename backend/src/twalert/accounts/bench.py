"""同期比較基準：0050 買進持有、0050 200 日均線趨勢法（收盤站上 → 隔日持有，跌破 → 隔日空手）。
狀態存在帳戶 state["bench"]，逐日累乘，帳戶重算時可重播。"""
from __future__ import annotations

from .. import history as H
from ..signals import panel as P

BENCH = "0050"
MA = 200


def closes(code: str, upto: str, n: int) -> list[float]:
    out = []
    for d in H.dates("twse_price", upto)[-n:]:
        for r in H.load("twse_price", d):
            if P.code_of(r) == code:
                v = P._first(r, "收盤價")
                if v:
                    out.append(v)
                break
    return out


def init(upto: str) -> dict:
    hist = closes(BENCH, upto, MA)
    return {"hist": hist, "bh": 1.0, "trend": 1.0, "hold": bool(hist) and len(hist) >= MA and hist[-1] > sum(hist) / len(hist)}


def step(st: dict, close: float | None) -> dict:
    """用當日收盤更新；回傳 {bh, trend}（相對起始日的倍數）。"""
    h = st["hist"]
    if close and h:
        r = close / h[-1]
        st["bh"] *= r
        if st["hold"]:
            st["trend"] *= r
    if close:
        h.append(close)
        del h[:-MA]
        st["hold"] = len(h) >= MA and close > sum(h) / len(h)
    return {"bh": round(st["bh"], 5), "trend": round(st["trend"], 5)}
