"""A3 虛擬帳戶簿記：零股成交（股數＝金額÷股價，無條件捨去）、手續費（含折扣與零股最低收費）、證交稅、滑價。
・盤中通知：以通知當下價格＋滑價成交（當日）
・盤後訊號：掛到隔日，以隔日開盤價＋滑價成交
・同時多個訊號依分數排序；單檔上限 max_weight、最多 max_positions 檔；階段（gate）限制動用比例與單筆最大虧損
數值全部來自私人 params（accounts.json、costs.json、gate.json）。"""
from __future__ import annotations
import math

from .. import costs as C


def new_book(capital: float, start: str) -> dict:
    return {"capital": float(capital), "cash": float(capital), "start": start, "positions": [], "trades": [],
            "curve": [], "pending": [], "pending_sell": []}


def equity(b: dict) -> float:
    return b["cash"] + sum(p["qty"] * p["last"] for p in b["positions"])


def unrealized(b: dict) -> float:
    return sum(p["qty"] * p["last"] - p["cost"] for p in b["positions"])


def _fee(c: C.Costs, amt: float, qty: int) -> float:
    return c.fee(amt, odd=qty % 1000 != 0)


def buy(b: dict, d: str, o: dict, px: float, cfg: dict, c: C.Costs, stage: dict) -> dict | None:
    """o：{code, name, score, src, signals, themes, industry, is_etf}；px：未含滑價的成交參考價。"""
    if any(p["code"] == o["code"] for p in b["positions"]) or len(b["positions"]) >= cfg["max_positions"]:
        return None
    fill = c.buy_px(px)
    eq = equity(b)
    deploy = stage.get("deploy", 1.0)
    base = b["capital"] * deploy if deploy < 1 else max(eq, 0)
    invested = sum(p["cost"] for p in b["positions"])
    room = max(0.0, b["capital"] * deploy - invested) if deploy < 1 else b["cash"]
    budget = min(base * cfg["max_weight"], room, b["cash"])
    if stage.get("max_trade_loss") and cfg.get("stop_loss"):
        budget = min(budget, eq * stage["max_trade_loss"] / cfg["stop_loss"])
    qty = math.floor(budget / (fill * (1 + c.fee_rate)))
    while qty > 0 and qty * fill + _fee(c, qty * fill, qty) > b["cash"]:
        qty -= 1
    if qty <= 0:
        return None
    amt = qty * fill
    fee = _fee(c, amt, qty)
    b["cash"] -= amt + fee
    p = {"code": o["code"], "name": o.get("name", ""), "qty": qty, "price": round(fill, 4), "last": px,
         "buy_date": d, "cost": round(amt + fee, 2), "fee": round(fee, 2), "is_etf": o.get("is_etf", o["code"].startswith("00")),
         "score": o.get("score"), "src": o.get("src", ""), "signals": (o.get("signals") or [])[:6],
         "themes": o.get("themes") or [], "industry": o.get("industry", ""), "stage": stage.get("name", "sim"),
         "days": 0, "fsell": 0}
    b["positions"].append(p)
    return {"type": "buy", **p}


def sell(b: dict, d: str, p: dict, px: float, why: str, c: C.Costs) -> dict:
    fill = c.sell_px(px)
    amt = p["qty"] * fill
    fee = _fee(c, amt, p["qty"]) + amt * c.tax_rate(p["is_etf"])
    b["cash"] += amt - fee
    pnl = amt - fee - p["cost"]
    t = {**p, "sell_date": d, "sell_price": round(fill, 4), "pnl": round(pnl, 2),
         "ret_pct": round(pnl / p["cost"] * 100, 2), "reason": why}
    b["positions"] = [x for x in b["positions"] if x is not p]
    b["trades"].append(t)
    return {"type": "sell", **t}


def mark(b: dict, d: str, day: dict[str, dict], bench: dict | None = None) -> None:
    """收盤後更新市價、持有天數、外資連賣天數，記一筆淨值。"""
    for p in b["positions"]:
        r = day.get(p["code"]) or {}
        if r.get("close"):
            p["last"] = r["close"]
            if p["buy_date"] != d:
                p["days"] += 1
        f = r.get("fnet")
        if f is not None:
            p["fsell"] = p["fsell"] + 1 if f < 0 else 0
    b["curve"].append({"d": d, "equity": round(equity(b), 0), **(bench or {})})


def exits(b: dict, d: str, cfg: dict, c: C.Costs) -> list[dict]:
    """收盤出場（短線規則）：停損、停利、外資連賣、持有到期。當日買進者不出場。"""
    ev = []
    for p in list(b["positions"]):
        if p["buy_date"] == d:
            continue
        ret = p["last"] / p["price"] - 1
        why = None
        if cfg.get("stop_loss") and ret <= -cfg["stop_loss"]:
            why = "停損"
        elif cfg.get("take_profit") and ret >= cfg["take_profit"]:
            why = "停利"
        elif cfg.get("exit_foreign_sell_days") and p["fsell"] >= cfg["exit_foreign_sell_days"]:
            why = f"外資連賣 {p['fsell']} 日"
        elif cfg.get("max_hold_days") and p["days"] >= cfg["max_hold_days"]:
            why = "持有到期"
        if why:
            ev.append(sell(b, d, p, p["last"], why, c))
    return ev


def run_day(b: dict, d: str, day: dict[str, dict], cfg: dict, c: C.Costs, stage: dict,
            intraday: list[dict], next_cands: list[dict], sell_codes: dict[str, str],
            bench: dict | None = None) -> list[dict]:
    """一天的完整流程（盤後執行）：
    1 開盤：執行昨日掛的賣單、買單（隔日開盤價）
    2 盤中：通知成交（通知價）
    3 收盤：更新市價 → 規則出場 → 掛明日單（sell_codes：明日開盤賣；next_cands：明日開盤買）"""
    ev = []
    for s in b.pop("pending_sell", []):
        p = next((x for x in b["positions"] if x["code"] == s["code"]), None)
        r = day.get(s["code"]) or {}
        if p and (r.get("open") or r.get("close")):
            ev.append(sell(b, d, p, r.get("open") or r["close"], s["reason"], c))
    for o in sorted(b.pop("pending", []), key=lambda x: -(x.get("score") or 0)):
        r = day.get(o["code"]) or {}
        if r.get("open"):
            e = buy(b, d, {**o, "src": "盤後"}, r["open"], cfg, c, stage)
            if e:
                ev.append(e)
    for o in sorted(intraday, key=lambda x: -(x.get("score") or 0)):
        if o.get("price"):
            e = buy(b, d, {**o, "src": "盤中"}, o["price"], cfg, c, stage)
            if e:
                ev.append(e)
    mark(b, d, day, bench)
    ev += exits(b, d, cfg, c)
    b["curve"][-1]["equity"] = round(equity(b), 0)
    held = {p["code"] for p in b["positions"]}
    b["pending_sell"] = [{"code": k, "reason": v} for k, v in sell_codes.items() if k in held]
    b["pending"] = [o for o in next_cands if o["code"] not in held][: cfg["max_positions"] * 2]
    return ev
