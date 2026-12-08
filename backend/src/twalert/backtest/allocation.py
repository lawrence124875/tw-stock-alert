"""資產配置回測：多檔 ETF＋現金，自訂比例與再平衡規則（只用盤後收盤價，含還原權值）。
再平衡規則：none｜monthly｜quarterly｜yearly｜band:X（任一資產偏離目標超過 X 個百分點），可用 + 組合，如 yearly+band:10。"""
from __future__ import annotations
import pandas as pd

from ..config import FEE_RATE, TAX_ETF
from .metrics import summarize

CASH = "CASH"


def parse_mix(s: str) -> dict[str, float]:
    """'0050:50,00631L:50' → {'0050': .5, '00631L': .5}；不足 100 自動補現金。"""
    w = {k.strip(): float(v) / 100 for k, v in (p.split(":") for p in s.split(",") if p.strip())}
    rest = round(1 - sum(w.values()), 6)
    if rest < -1e-6:
        raise ValueError(f"比例超過 100%：{s}")
    if rest > 1e-6:
        w[CASH] = w.get(CASH, 0) + rest
    return w


def _period_key(d, freq: str):
    return {"monthly": (d.year, d.month), "quarterly": (d.year, (d.month - 1) // 3),
            "yearly": d.year}[freq]


def run(px: pd.DataFrame, weights: dict[str, float], rule: str = "none",
        cash_rate: float = 0.0, capital: float = 1_000_000) -> dict:
    """px：index=日期、欄=代號的還原收盤價（需已對齊、無缺值）。"""
    assets = [a for a in weights if a != CASH]
    px = px[assets].dropna()
    parts = [p for p in rule.split("+") if p and p != "none"]
    freq = next((p for p in parts if p in ("monthly", "quarterly", "yearly")), None)
    band = next((float(p.split(":")[1]) / 100 for p in parts if p.startswith("band:")), None)
    daily_cash = (1 + cash_rate) ** (1 / 252) - 1

    def trade(hold: dict, target_total: float) -> float:
        cost = 0.0
        for a in assets:
            diff = target_total * weights[a] - hold[a]
            cost += abs(diff) * FEE_RATE + (-diff * TAX_ETF if diff < 0 else 0)
        return cost

    hold = {a: 0.0 for a in assets} | {CASH: capital}
    cost0 = trade(hold, capital)
    total = capital - cost0
    hold = {a: total * weights[a] for a in assets} | {CASH: total * weights.get(CASH, 0)}
    nav, n_reb, costs = [total], 0, cost0
    prev = px.iloc[0]
    last_key = _period_key(px.index[0], freq) if freq else None
    for d, row in px.iloc[1:].iterrows():
        for a in assets:
            hold[a] *= row[a] / prev[a]
        hold[CASH] *= 1 + daily_cash
        prev = row
        total = sum(hold.values())
        due = False
        if freq:
            k = _period_key(d, freq)
            due, last_key = k != last_key, k
        if band is not None and not due:
            due = any(abs(hold[a] / total - weights.get(a, 0)) > band for a in hold)
        if due and any(abs(hold[a] - total * weights.get(a, 0)) > total * 1e-6 for a in hold):
            c = trade(hold, total)
            total -= c
            costs += c
            n_reb += 1
            hold = {a: total * weights[a] for a in assets} | {CASH: total * weights.get(CASH, 0)}
        nav.append(total)
    out = summarize(pd.Series(nav, index=px.index), capital)
    out.update(rebalances=n_reb, cost_pct=round(costs / capital * 100, 2))
    return out
