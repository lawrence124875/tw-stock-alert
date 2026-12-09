"""A3 報表：淨值、已實現／未實現損益、總報酬、年化、勝率、獲利因子、最大回撤；
同期 0050 買進持有、0050 200 日均線趨勢法；依階段／題材／訊號組合分組。"""
from __future__ import annotations
from datetime import datetime

import pandas as pd

from .book import equity, unrealized


def mdd(eq: list[float]) -> float:
    s = pd.Series(eq, dtype=float)
    return round(float((s / s.cummax() - 1).min() * 100), 2) if len(s) else 0.0


def _years(d0: str, d1: str) -> float:
    a, b = (datetime.strptime(x, "%Y%m%d") for x in (d0, d1))
    return max((b - a).days / 365.25, 1 / 365.25)


def cagr(total_pct: float, yrs: float) -> float:
    return round(((1 + total_pct / 100) ** (1 / yrs) - 1) * 100, 2) if total_pct > -100 else -100.0


def trade_stats(tr: list[dict]) -> dict:
    wins = [t["pnl"] for t in tr if t["pnl"] > 0]
    loss = [t["pnl"] for t in tr if t["pnl"] <= 0]
    return {"n": len(tr), "win_rate": round(len(wins) / len(tr) * 100, 1) if tr else None,
            "profit_factor": round(sum(wins) / -sum(loss), 2) if loss and sum(loss) < 0 else (None if not wins else 99.0),
            "avg_ret": round(sum(t["ret_pct"] for t in tr) / len(tr), 2) if tr else None,
            "pnl": round(sum(t["pnl"] for t in tr), 0)}


def groups(tr: list[dict], key) -> list[dict]:
    g: dict[str, list[dict]] = {}
    for t in tr:
        for k in key(t):
            g.setdefault(k, []).append(t)
    return sorted([{"key": k, **trade_stats(v)} for k, v in g.items()], key=lambda x: -x["n"])[:20]


def combo(t: dict) -> list[str]:
    return ["＋".join(s.split(" ")[0] for s in t.get("signals", [])[:2]) or "（無）"]


def summarize(b: dict) -> dict:
    cur = b["curve"]
    cap = b["capital"]
    eq = equity(b)
    total = (eq / cap - 1) * 100
    yrs = _years(cur[0]["d"], cur[-1]["d"]) if cur else 1.0
    out = {"capital": cap, "start": b["start"], "date": cur[-1]["d"] if cur else b["start"],
           "equity": round(eq, 0), "cash": round(b["cash"], 0),
           "realized": round(sum(t["pnl"] for t in b["trades"]), 0), "unrealized": round(unrealized(b), 0),
           "total_return": round(total, 2), "cagr": cagr(total, yrs) if len(cur) > 20 else None,
           "max_drawdown": mdd([c["equity"] for c in cur]), "days": len(cur),
           **{f"trade_{k}": v for k, v in trade_stats(b["trades"]).items()}}
    for k, lab in (("bh", "bench_bh"), ("trend", "bench_trend")):
        xs = [c[k] for c in cur if c.get(k)]
        if xs:
            tot = (xs[-1] - 1) * 100
            out[lab] = {"total_return": round(tot, 2), "cagr": cagr(tot, yrs) if len(cur) > 20 else None, "max_drawdown": mdd(xs)}
    out["by_stage"] = groups(b["trades"], lambda t: [t.get("stage", "sim")])
    out["by_theme"] = groups(b["trades"], lambda t: t.get("themes") or ["（無題材）"])
    out["by_combo"] = groups(b["trades"], combo)
    out["by_src"] = groups(b["trades"], lambda t: [t.get("src") or "?"])
    return out
