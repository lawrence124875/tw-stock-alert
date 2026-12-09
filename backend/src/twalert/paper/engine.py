"""模組7：模擬交易（自動依名單買進，停損／停利／外資轉連賣／持有上限出場；含手續費與證交稅）。
參數在私人 repo params/paper.json：capital, entry_min_score, max_positions, max_weight,
stop_loss, take_profit, exit_foreign_sell_days, max_hold_days。回測（模組4）共用 step()。"""
from __future__ import annotations
import math
from dataclasses import dataclass, field

import pandas as pd

from .. import history as H
from .. import costs as C
from ..data import store

BENCH = "0050"


def buy_cost(amt: float, c: C.Costs | None = None) -> float:
    c = c or C.Costs()
    return c.fee(amt)


def sell_cost(amt: float, is_etf: bool, c: C.Costs | None = None, gross: bool = False) -> float:
    if gross:
        return 0.0
    c = c or C.Costs()
    return c.fee(amt) + amt * c.tax_rate(is_etf)


@dataclass
class Book:
    cash: float
    positions: list[dict] = field(default_factory=list)
    trades: list[dict] = field(default_factory=list)
    curve: list[dict] = field(default_factory=list)   # {d, equity, bench}
    bench0: float | None = None

    def equity(self, px: dict[str, float]) -> float:
        return self.cash + sum(p["qty"] * px.get(p["code"], p["last"]) for p in self.positions)

    @classmethod
    def load(cls, d: dict) -> "Book":
        return cls(**d)


def step(b: Book, ymd: str, px: dict[str, float], fsell: dict[str, int],
         cands: list[dict], cfg: dict, bench_px: float | None = None,
         costs: C.Costs | None = None, gross: bool = False) -> list[dict]:
    """收盤後執行一天：先出場、再進場（皆以當日收盤價成交，扣成本時另計滑價）。回傳當日事件。
    gross=True：扣成本前（無手續費、稅、滑價），供報告對照。"""
    costs = C.Costs(fee_discount=0.0) if gross else (costs or C.Costs())
    ev = []
    keep = []
    for p in b.positions:
        c = px.get(p["code"])
        if c is None:
            keep.append(p)
            continue
        p["last"] = c
        p["days"] = p.get("days", 0) + 1
        ret = c / p["price"] - 1
        why = None
        if ret <= -cfg["stop_loss"]:
            why = "停損"
        elif ret >= cfg["take_profit"]:
            why = "停利"
        elif fsell.get(p["code"], 0) >= cfg["exit_foreign_sell_days"]:
            why = f"外資連賣 {fsell[p['code']]} 日"
        elif p["days"] >= cfg["max_hold_days"]:
            why = "持有到期"
        if why is None:
            keep.append(p)
            continue
        amt = costs.sell_px(c) * p["qty"]
        fee = sell_cost(amt, p["is_etf"], costs, gross)
        b.cash += amt - fee
        pnl = amt - fee - p["cost"]
        t = {**p, "sell_date": ymd, "sell_price": c, "pnl": round(pnl, 0),
             "ret_pct": round(pnl / p["cost"] * 100, 2), "reason": why}
        b.trades.append(t)
        ev.append({"type": "sell", **t})
    b.positions = keep
    eq = b.equity(px)
    held = {p["code"] for p in b.positions}
    for c in sorted(cands, key=lambda x: -x["score"]):
        if len(b.positions) >= cfg["max_positions"]:
            break
        if c["code"] in held or c["score"] < cfg["entry_min_score"] or not c.get("close"):
            continue
        price = costs.buy_px(c["close"])
        budget = min(eq * cfg["max_weight"], b.cash / (1 + costs.fee_rate))
        qty = math.floor(budget / price)
        if qty <= 0:
            continue
        amt = price * qty
        fee = buy_cost(amt, costs)
        b.cash -= amt + fee
        p = {"code": c["code"], "name": c.get("name", ""), "qty": qty, "price": price, "last": price,
             "buy_date": ymd, "cost": round(amt + fee, 0), "is_etf": c["code"].startswith("00"),
             "score": c["score"], "signals": c.get("details", [])[:6], "days": 0}
        b.positions.append(p)
        held.add(c["code"])
        ev.append({"type": "buy", **p})
    if bench_px and b.bench0 is None:
        b.bench0 = bench_px
    b.curve.append({"d": ymd, "equity": round(b.equity(px), 0),
                    "bench": round(bench_px / b.bench0, 4) if bench_px and b.bench0 else None})
    return ev


def stats(b: Book, capital: float) -> dict:
    tr = b.trades
    wins = [t for t in tr if t["pnl"] > 0]
    eq = pd.Series([c["equity"] for c in b.curve], dtype=float)
    mdd = float((eq / eq.cummax() - 1).min() * 100) if len(eq) else 0.0
    bench = [c["bench"] for c in b.curve if c.get("bench")]
    combos: dict[str, list[float]] = {}
    for t in tr:  # 訊號組合有效性：以前兩個指標名稱當組合
        k = "＋".join(s.split(" ")[0] for s in t.get("signals", [])[:2]) or "（無）"
        combos.setdefault(k, []).append(t["ret_pct"])
    return {"trades": len(tr), "win_rate": round(len(wins) / len(tr) * 100, 1) if tr else None,
            "total_return": round((eq.iloc[-1] / capital - 1) * 100, 2) if len(eq) else 0.0,
            "bench_return": round((bench[-1] - 1) * 100, 2) if bench else None,
            "max_drawdown": round(mdd, 2),
            "combos": sorted([{"combo": k, "n": len(v), "avg_ret": round(sum(v) / len(v), 2),
                               "win_rate": round(sum(x > 0 for x in v) / len(v) * 100, 1)}
                              for k, v in combos.items()], key=lambda x: -x["n"])[:15]}


def foreign_sell_streak(p) -> dict[str, int]:
    from ..signals.score import _streak
    fn = p["fnet"]
    return {} if fn.empty else _streak(fn.fillna(0) < 0).to_dict()


def daily(ymd: str, lists: dict) -> dict:
    cfg = H.params("paper")
    if cfg is None:
        print("[paper] 無 params/paper.json，略過模擬交易")
        return {}
    st = H.read_json("paper/state.json")
    b = Book.load(st) if st else Book(cash=float(cfg["capital"]))
    if b.curve and b.curve[-1]["d"] >= ymd:
        print("[paper] 今日已執行")
        return {"positions": b.positions}
    from ..signals import panel as P
    p = P.build(P.trading_days(ymd, 20))
    last = p["close"].iloc[-1].dropna().to_dict()
    ev = step(b, ymd, last, foreign_sell_streak(p), lists["stocks"] + lists["etfs"], cfg, last.get(BENCH), C.load())
    H.write_json("paper/state.json", b.__dict__)
    s = stats(b, cfg["capital"])
    out = {"date": ymd, "cash": round(b.cash), "equity": b.curve[-1]["equity"], "stats": s,
           "positions": b.positions, "trades": b.trades[-200:], "curve": b.curve[-1250:], "events": ev}
    db = store.firestore()
    if db is not None:
        db.collection(store.col("paper")).document("auto").set(out)
    return out


def summary_lines(o: dict) -> list[str]:
    if not o.get("stats"):
        return []
    L = ["【模擬交易】"]
    for e in o.get("events", []):
        if e["type"] == "buy":
            L.append(f"買進 {e['code']} {e['name']} {e['qty']} 股 @ {e['price']}")
        else:
            L.append(f"賣出 {e['code']} {e['name']} @ {e['sell_price']}（{e['reason']}，{e['ret_pct']:+.2f}%）")
    s = o["stats"]
    L.append(f"總資產 {o['equity']:,.0f}｜累計 {s['total_return']:+.2f}%｜同期 0050 "
             f"{s['bench_return'] if s['bench_return'] is not None else '-'}%")
    return L
