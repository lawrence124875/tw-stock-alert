"""A5 上線門檻與階段：模擬(sim) → 虛擬小額(small) → 虛擬正常資金(normal)，自動升降級。
全部數值在私人 params/gate.json：
{"stages": {"sim": {"deploy": 1}, "small": {"deploy": 動用比例, "max_trade_loss": 單筆最大虧損比例}, "normal": {"deploy": 1}},
 "up_sim": {"min_months", "min_trades", "min_pf", "max_mdd", "mdd_vs_bt", "win_gap_pp", "health_weeks", "pullback"},
 "up_small": {"min_months", "max_ret_gap_pp", "max_win_gap_pp"},
 "down": {"max_mdd", "red_weeks"}}
升級條件須全部達標；中途改參數（params 雜湊改變）或改本金 → 重新計時。"""
from __future__ import annotations
import hashlib
import json
from datetime import datetime

from .. import history as H
from .report import mdd, trade_stats

ORDER = ["sim", "small", "normal"]
LABEL = {"sim": "模擬", "small": "虛擬小額", "normal": "虛擬正常資金"}
WATCH = ("scoring", "accounts", "costs", "risk", "gate", "paper", "advice", "us_etf")


def params_hash() -> str:
    blob = {k: H.params(k) for k in WATCH}
    if blob.get("accounts"):  # 本金另外處理（改本金會封存重算），不算參數變更
        blob["accounts"] = {a: {k: v for k, v in (c or {}).items() if k != "capital"}
                            for a, c in blob["accounts"].items() if isinstance(c, dict)}
    return hashlib.sha1(json.dumps(blob, sort_keys=True, default=str).encode()).hexdigest()[:12]


def months(d0: str, d1: str) -> float:
    a, b = (datetime.strptime(x, "%Y%m%d") for x in (d0, d1))
    return (b - a).days / 30.44


def _since(book: dict, d0: str) -> tuple[list[dict], list[dict]]:
    return [c for c in book["curve"] if c["d"] >= d0], [t for t in book["trades"] if t["sell_date"] >= d0]


def _ret(curve: list[dict], key: str = "equity") -> float | None:
    xs = [c[key] for c in curve if c.get(key)]
    return (xs[-1] / xs[0] - 1) * 100 if len(xs) >= 2 else None


def bt_ref() -> dict:
    """回測基準（訊號回測最長期間的模擬組合）：勝率、最大回撤。"""
    r = H.read_json("backtest/signals.json") or {}
    per = list((r.get("periods") or {}).values())
    m = per[-1]["portfolio"] if per else {}
    return {"win_rate": m.get("win_rate"), "max_drawdown": m.get("max_drawdown")}


def health_log(st: dict) -> list[dict]:
    h = H.read_json("backtest/health.json") or {}
    log = st.setdefault("health", [])
    if h.get("date") and (not log or log[-1]["date"] != h["date"]):
        log.append({"date": h["date"], "red": bool(h.get("alert"))})
        del log[:-26]
    return log


def check_up_sim(st: dict, today: str, g: dict) -> list[tuple[str, bool, str]]:
    """回傳檢查清單 [(項目, 是否達標, 目前值)]，App「成績單」顯示。"""
    u = g["up_sim"]
    d0 = st["gate_start"]
    cur, tr = _since(st["sim"], d0)
    s = trade_stats(tr)
    ret = _ret(cur)
    bh = _ret(cur, "bh")
    dd = mdd([c["equity"] for c in cur])
    bt = bt_ref()
    logs = [x for x in st.get("health", []) if x["date"] >= d0][-u["health_weeks"]:]
    bh_dd = mdd([c["bh"] for c in cur if c.get("bh")])
    m = months(d0, today)
    L = [
        (f"跑滿 {u['min_months']} 個月", m >= u["min_months"], f"{m:.1f} 個月"),
        (f"已結算 ≥ {u['min_trades']} 筆", s["n"] >= u["min_trades"], f"{s['n']} 筆"),
        ("扣成本後報酬 > 0", ret is not None and ret > 0, f"{ret:.2f}%" if ret is not None else "-"),
        ("贏過同期 0050", ret is not None and bh is not None and ret > bh, f"0050 {bh:.2f}%" if bh is not None else "-"),
        (f"獲利因子 ≥ {u['min_pf']}", (s["profit_factor"] or 0) >= u["min_pf"], str(s["profit_factor"])),
        (f"最大回撤 ≤ {u['max_mdd']}%", -dd <= u["max_mdd"], f"{dd:.2f}%"),
        (f"最大回撤 ≤ 回測 × {u['mdd_vs_bt']}", bt["max_drawdown"] is not None and -dd <= -bt["max_drawdown"] * u["mdd_vs_bt"],
         f"回測 {bt['max_drawdown']}%"),
        (f"勝率 ≥ 回測 − {u['win_gap_pp']} 個百分點", s["win_rate"] is not None and bt["win_rate"] is not None
         and s["win_rate"] >= bt["win_rate"] - u["win_gap_pp"], f"{s['win_rate']}%／回測 {bt['win_rate']}%"),
        (f"健康度連續 {u['health_weeks']} 週正常", len(logs) >= u["health_weeks"] and not any(x["red"] for x in logs),
         f"{sum(not x['red'] for x in logs)}/{u['health_weeks']} 週"),
        (f"期間經歷大盤回檔 ≥ {u['pullback']}%", -bh_dd >= u["pullback"], f"0050 最大回檔 {bh_dd:.2f}%"),
    ]
    return L


def check_up_small(st: dict, today: str, g: dict) -> list[tuple[str, bool, str]]:
    u = g["up_small"]
    d0 = st["stage_since"]
    live = st.get("live") or {"curve": [], "trades": []}
    lc, lt = _since(live, d0)
    sc, stt = _since(st["sim"], d0)
    lr, sr = _ret(lc), _ret(sc)
    lw, sw = trade_stats(lt)["win_rate"], trade_stats(stt)["win_rate"]
    m = months(d0, today)
    return [
        (f"小額跑滿 {u['min_months']} 個月", m >= u["min_months"], f"{m:.1f} 個月"),
        (f"報酬與模擬差 ≤ {u['max_ret_gap_pp']} 個百分點", lr is not None and sr is not None and abs(lr - sr) <= u["max_ret_gap_pp"],
         f"小額 {lr if lr is None else round(lr, 2)}%／模擬 {sr if sr is None else round(sr, 2)}%"),
        (f"勝率與模擬差 ≤ {u['max_win_gap_pp']} 個百分點", lw is not None and sw is not None and abs(lw - sw) <= u["max_win_gap_pp"],
         f"小額 {lw}%／模擬 {sw}%"),
    ]


def check_down(st: dict, g: dict) -> list[str]:
    dn = g["down"]
    why = []
    live = st.get("live")
    if live:
        cur, _ = _since(live, st["stage_since"])
        dd = mdd([c["equity"] for c in cur])
        if -dd > dn["max_mdd"]:
            why.append(f"最大回撤 {dd:.2f}% 超過 {dn['max_mdd']}%")
    logs = st.get("health", [])[-dn["red_weeks"]:]
    if len(logs) >= dn["red_weeks"] and all(x["red"] for x in logs):
        why.append(f"健康度連續 {dn['red_weeks']} 週紅燈")
    return why


def evaluate(st: dict, today: str, g: dict) -> dict | None:
    """回傳升降級事件 {from, to, reasons} 或 None；同時更新 st["checklist"]。"""
    health_log(st)
    h = params_hash()
    if st.get("params_hash") != h:
        st["params_hash"], st["gate_start"] = h, today
        st.setdefault("events", []).append({"d": today, "type": "reset", "why": "參數變更，上線門檻重新計時"})
    stage = st.get("stage", "sim")
    st["checklist"] = {"sim→small": check_up_sim(st, today, g)}
    if stage == "small":
        st["checklist"]["small→normal"] = check_up_small(st, today, g)
    ev = None
    if stage != "sim" and (why := check_down(st, g)):
        ev = {"from": stage, "to": ORDER[ORDER.index(stage) - 1], "reasons": why}
    elif stage == "sim" and all(ok for _, ok, _ in st["checklist"]["sim→small"]):
        ev = {"from": "sim", "to": "small", "reasons": ["上線門檻全部達標"]}
    elif stage == "small" and all(ok for _, ok, _ in st["checklist"]["small→normal"]):
        ev = {"from": "small", "to": "normal", "reasons": ["小額期滿且績效與模擬一致"]}
    if ev:
        st["stage"], st["stage_since"] = ev["to"], today
        if ev["to"] == "sim":
            st["gate_start"] = today
        st.setdefault("events", []).append({"d": today, "type": "stage", **ev})
    return ev
