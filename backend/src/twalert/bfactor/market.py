"""B1 大盤風險燈號（紅／黃／綠）：台指期外資未平倉淨口數、標普 500、新台幣匯率三項合成。
參數在私人 params/market.json：
{"fut": {"bull": 口數, "bear": 口數}, "sp": {"ma": 天數, "drop5": 5日跌幅%},
 "fx": {"move5": 5日升貶%}, "green": 合計分下限, "red": 合計分上限,
 "apply": {"red": 買進分數乘數, "yellow": 乘數}}   ← apply 只有在回測有效（factor/b_eval.json market.valid）時才套用
每項 +1／0／−1，合計 ≥ green 綠燈、≤ red 紅燈，其餘黃燈。"""
from __future__ import annotations
from datetime import date, datetime, timedelta

import pandas as pd

from .. import history as H

COLORS = {"green": "綠燈", "yellow": "黃燈", "red": "紅燈"}


def parts(fut: float | None, sp: pd.Series, fx5: float | None, cfg: dict) -> dict:
    """sp：截至當日（台灣日期前一晚）的標普收盤序列。回傳各項 {值, 分數, 說明}。"""
    out = {}
    if fut is not None and pd.notna(fut):
        s = 1 if fut >= cfg["fut"]["bull"] else -1 if fut <= cfg["fut"]["bear"] else 0
        out["fut"] = {"value": float(fut), "score": s, "text": f"外資台指期淨未平倉 {fut:+,.0f} 口"}
    ma = cfg["sp"]["ma"]
    if len(sp) >= ma:
        last, avg = float(sp.iloc[-1]), float(sp.iloc[-ma:].mean())
        c5 = (last / float(sp.iloc[-6]) - 1) * 100 if len(sp) > 5 else 0.0
        s = -1 if last < avg else (1 if c5 > -cfg["sp"]["drop5"] else 0)
        out["sp"] = {"value": round(c5, 2), "score": s,
                     "text": f"標普 500 {'站上' if last >= avg else '跌破'} {ma} 日均線，近 5 日 {c5:+.2f}%"}
    if fx5 is not None and pd.notna(fx5):
        m = cfg["fx"]["move5"]
        s = 1 if fx5 >= m else -1 if fx5 <= -m else 0
        out["fx"] = {"value": round(fx5, 2), "score": s, "text": f"新台幣近 5 日{'升' if fx5 >= 0 else '貶'}值 {abs(fx5):.2f}%"}
    return out


def color(p: dict, cfg: dict) -> str:
    t = sum(x["score"] for x in p.values())
    return "green" if t >= cfg["green"] else "red" if t <= cfg["red"] else "yellow"


def sp_series(start: date, end: date | None = None) -> pd.Series:
    from ..yahoo import daily
    df = daily("SP500", start, end)
    return df["close"] if not df.empty else pd.Series(dtype=float)


def history_lights(dates: list[str], fut: pd.Series, fx: pd.Series, sp: pd.Series, cfg: dict) -> pd.Series:
    """每個台股交易日的燈號（標普只用台灣日期以前的收盤，不偷看）。"""
    out = {}
    fx5 = -(fx / fx.shift(5) - 1) * 100
    spd = pd.Series(sp.values, index=pd.to_datetime(sp.index))
    for d in dates:
        t = pd.Timestamp(datetime.strptime(d, "%Y%m%d"))
        s = spd[spd.index < t].iloc[-(cfg["sp"]["ma"] + 10):]
        p = parts(fut.get(d), s, fx5.get(d), cfg)
        if len(p) == 3:
            out[d] = color(p, cfg)
    return pd.Series(out, dtype=object)


def today(ymd: str, p) -> dict | None:
    """p：signals.panel.Panel（含 fx、fut_oi）。"""
    cfg = H.params("market")
    if not cfg:
        return None
    d = datetime.strptime(ymd, "%Y%m%d").date()
    try:
        sp = sp_series(d - timedelta(days=int(cfg["sp"]["ma"] * 1.6) + 20), d)
        sp = sp[sp.index < d]
    except Exception as e:  # noqa: BLE001
        print(f"[market] 標普失敗：{e}")
        sp = pd.Series(dtype=float)
    fx = p.fx
    fx5 = -(fx.iloc[-1] / fx.iloc[-6] - 1) * 100 if fx is not None and len(fx) > 5 else None
    pr = parts(p.fut_oi.iloc[-1] if p.fut_oi is not None else None, sp, fx5, cfg)
    c = color(pr, cfg) if pr else "yellow"
    ev = (H.read_json("factor/b_eval.json") or {}).get("factors", {}).get("market", {})
    mult = (cfg.get("apply") or {}).get(c) if ev.get("valid") else None
    return {"date": ymd, "color": c, "label": COLORS[c], "parts": pr, "valid": bool(ev.get("valid")),
            "multiplier": mult, "eval": {k: ev.get(k) for k in ("by_color", "spread", "verdict") if k in ev}}


def apply(items: list[dict], light: dict | None) -> None:
    """燈號經回測有效才打折買進分數；無效只顯示。"""
    if not light or not light.get("multiplier"):
        return
    for x in items:
        x.setdefault("raw_score", x["score"])
        x["score"] = round(x["score"] * light["multiplier"], 1)
        x.setdefault("notes", []).append(f"大盤{light['label']}：分數 × {light['multiplier']}")
