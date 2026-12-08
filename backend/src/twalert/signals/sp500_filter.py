"""大盤風險過濾：前一晚標普 500 大跌 → 隔天買進訊號分數打折，並加註「標普 500 參考」。
打折級距屬策略參數，只放私人 repo `params/sp500_filter.json`，格式：
{"tiers": [[跌幅門檻%, 分數倍率], ...]}，例如 [[-3, 0.7], [-1.5, 0.85]]（取最嚴重的符合級距）。"""
from __future__ import annotations
import json
import os
from pathlib import Path

NOTE = "標普 500 參考"


def load_tiers() -> list[list[float]] | None:
    p = Path(os.getenv("DATA_DIR", "")) / "params" / "sp500_filter.json"
    if not p.is_file():
        return None  # 無參數 → 不打折（呼叫端應提醒）
    return json.loads(p.read_text("utf-8"))["tiers"]


def factor(chg_pct: float | None, tiers: list[list[float]] | None) -> float:
    if chg_pct is None or not tiers:
        return 1.0
    for th, f in sorted(tiers):  # 門檻由低到高，先命中最嚴重的
        if chg_pct <= th:
            return float(f)
    return 1.0


def apply(signals: list[dict], chg_pct: float | None, tiers=None) -> list[dict]:
    """signals: [{"score": 0-100, "side": "buy"/"sell", ...}]；只動買進訊號，原地修改並回傳。"""
    tiers = load_tiers() if tiers is None else tiers
    f = factor(chg_pct, tiers)
    if f >= 1.0:
        return signals
    for s in signals:
        if s.get("side", "buy") != "buy":
            continue
        s["raw_score"] = s["score"]
        s["score"] = round(s["score"] * f, 1)
        s["sp500_ref"] = True
        s.setdefault("notes", []).append(f"{NOTE}：前晚標普 500 {chg_pct:+.2f}%，分數 ×{f:g}")
    return signals


def last_night_change(rows: list[dict]) -> float | None:
    """rows 來自資料來源 sp500（已只含台灣當日之前的美股交易日），取最後一筆漲跌幅。"""
    return float(rows[-1]["漲跌幅"]) if rows else None
