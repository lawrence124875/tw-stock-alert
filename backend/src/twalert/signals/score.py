"""模組2：短線評分（0–100）。指標由盤後資料計算；權重與區間全在私人 repo params/scoring.json：
{"stock": {"features": {"指標": [權重, 下限, 上限], ...}, "filters": {...}},
 "etf":   {...同上...}, "n": {"stock": 10, "etf": 10}, "push_threshold": 數字}
分數 = Σ 權重 × clip((值−下限)/(上限−下限), 0, 1) ÷ Σ 正權重 × 100；負權重為扣分（例：借券賣出增加）。
缺值的指標不計（也不進分母）；設 "missing": "zero" 則缺值算 0 分。"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .panel import Panel, is_etf, is_stock

LABELS = {
    "f_streak": ("外資連買", "{:.0f} 日"),
    "f_int5": ("近5日外資買超占成交量", "{:.1f}%"),
    "f_val5": ("近5日外資買超金額", "{:.2f} 億"),
    "t_sync": ("近5日投信買超占成交量", "{:.1f}%"),
    "rev_yoy": ("月營收年增", "{:.1f}%"),
    "mom20": ("股價相對20日均線", "{:+.1f}%"),
    "sbl_chg": ("借券賣出餘額增加占成交量", "{:.1f}%"),
    "unit_chg5": ("近5日受益權單位數變化", "{:+.2f}%"),
    "mkt_fx": ("近5日新台幣升值", "{:+.2f}%"),
    "mkt_fut": ("外資台指期未平倉淨口數變化", "{:+,.0f} 口"),
    "value20": ("20日均成交金額", "{:.1f} 億"),
    "fcost_gap": ("現價距外資成本", "{:+.1f}%"),
    "margin_chg": ("近5日融資增減占成交量", "{:+.1f}%"),
    "big_chg": ("400張大戶持股週變化", "{:+.2f} 個百分點"),
    "rev_fbuy": ("營收年增＋外資買超", "{:.1f}%"),
    "fx_fbuy": ("台幣升值＋外資買超", "{:+.2f}%"),
}
# B 規則：新因子回測有效（私人 factor/b_eval.json valid=true）才計分，否則只顯示
B_KEYS = ("fcost_gap", "margin_chg", "big_chg", "rev_fbuy", "fx_fbuy")


def b_valid() -> dict[str, bool]:
    from .. import history as H
    ev = (H.read_json("factor/b_eval.json") or {}).get("factors", {})
    return {k: bool(v.get("valid")) for k, v in ev.items()}


def _streak(pos: pd.DataFrame) -> pd.Series:
    """由最後一列往回數連續 True 的天數。"""
    a = pos.to_numpy()[::-1]
    cum = np.cumprod(a, axis=0)
    return pd.Series(cum.sum(axis=0), index=pos.columns)


def features(p: Panel, i: int = -1, rev: dict[str, float] | None = None,
             extra: dict[str, dict[str, float]] | None = None) -> pd.DataFrame:
    n = len(p.dates)
    i = i % n
    sl = lambda df, k: df.iloc[max(0, i - k + 1): i + 1]
    close, vol, fnet, tnet = p["close"], p["vol"], p["fnet"], p["tnet"]
    codes = close.columns[close.iloc[i].notna()]
    vol5 = sl(vol, 5).sum()
    f = pd.DataFrame(index=codes)
    f["f_streak"] = _streak((sl(fnet, 20).fillna(0) > 0)).reindex(codes)
    f["f_int5"] = (sl(fnet, 5).sum(min_count=1) / vol5 * 100).reindex(codes)
    f["f_val5"] = ((sl(fnet, 5) * sl(close, 5)).sum(min_count=1) / 1e8).reindex(codes)
    if not tnet.empty:
        t5 = sl(tnet, 5).sum(min_count=1)
        f["t_sync"] = (t5 / vol5 * 100).where(fnet.iloc[i] > 0).reindex(codes)
    if rev:
        f["rev_yoy"] = pd.Series(rev).reindex(codes)
    ma20 = sl(close, 20).mean()
    f["mom20"] = ((close.iloc[i] / ma20 - 1) * 100).where(sl(close, 20).count() >= 10).reindex(codes)
    if not p["sbl"].empty:
        f["sbl_chg"] = ((p["sbl"].iloc[i] - p["sbl_prev"].iloc[i]) / (vol5 / 5) * 100).reindex(codes)
    units = p["units"].ffill() if not p["units"].empty else None
    if units is not None and i >= 5:
        f["unit_chg5"] = ((units.iloc[i] / units.iloc[i - 5] - 1) * 100).reindex(codes)
    f["value20"] = ((sl(vol, 20) * sl(close, 20)).mean() / 1e8).reindex(codes)
    # ---- B 新因子（視窗內近似；回測版在 bfactor/matrices.py 用十年資料）----
    from ..bfactor import matrices as X
    if "fcost" not in p.t:  # 每列只用當日以前資料，整段算一次再取第 i 列（無前視）
        p.t["fcost"] = X.foreign_cost(fnet, close)
    fcost = p.t["fcost"].iloc[i]
    f["fcost"] = fcost.reindex(codes)
    f["fcost_gap"] = ((close.iloc[i] / fcost - 1) * 100).reindex(codes)
    if not p["margin"].empty and i >= 5:
        f["margin_chg"] = ((p["margin"].iloc[i] - p["margin"].iloc[i - 5]) * 1000 / vol5.where(vol5 > 0) * 100).reindex(codes)
    fb = (sl(fnet, 5).sum(min_count=1) > 0).reindex(codes).fillna(False)
    if rev:
        f["rev_fbuy"] = f["rev_yoy"].where(fb, 0.0)
    for k, m in (extra or {}).items():
        f[k] = pd.Series(m).reindex(codes)
    f["close"] = close.iloc[i].reindex(codes)
    fx, fut = p.fx, p.fut_oi
    if fx is not None and i >= 5 and pd.notna(fx.iloc[i]) and pd.notna(fx.iloc[i - 5]):
        f["mkt_fx"] = -(fx.iloc[i] / fx.iloc[i - 5] - 1) * 100
    if fut is not None and i >= 1 and pd.notna(fut.iloc[i]) and pd.notna(fut.iloc[i - 1]):
        f["mkt_fut"] = fut.iloc[i] - fut.iloc[i - 1]
    if "mkt_fx" in f:
        f["fx_fbuy"] = pd.Series(f["mkt_fx"], index=f.index).where(fb, 0.0)
    return f.replace([np.inf, -np.inf], np.nan)


def score(f: pd.DataFrame, cfg: dict, valid: dict[str, bool] | None = None) -> pd.Series:
    num = pd.Series(0.0, index=f.index)
    den = pd.Series(0.0, index=f.index)
    valid = b_valid() if valid is None else valid
    for k, (w, lo, hi) in cfg["features"].items():
        if k not in f or (k in B_KEYS and not valid.get(k)):
            continue
        x = ((f[k] - lo) / (hi - lo)).clip(0, 1)
        has = x.notna()
        num += (w * x).fillna(0)
        if w > 0:
            den += w if cfg.get("missing") == "zero" else has * w
    s = (num / den.replace(0, np.nan) * 100).clip(0, 100)
    return s.round(1)


def eligible(f: pd.DataFrame, flt: dict, excl: dict | None = None, risk: dict | None = None) -> pd.Series:
    ok = pd.Series(True, index=f.index)
    if excl:
        ok &= ~f.index.isin(list(excl))
    if risk and "min_value20" in risk:
        ok &= f["value20"] >= risk["min_value20"]
    if "min_value" in flt:
        ok &= f["value20"] >= flt["min_value"]
    if "min_price" in flt:
        ok &= f["close"] >= flt["min_price"]
    if flt.get("require_foreign_buy"):
        ok &= f["f_streak"] >= 1
    return ok


def details(row: pd.Series, keys, show_b: bool = True) -> list[str]:
    """計分指標說明；B 新因子（未納入計分者）附「（參考）」。"""
    out = []
    valid = b_valid() if show_b else {}
    for k in list(keys) + ([x for x in B_KEYS if x not in keys] if show_b else []):
        if k in LABELS and k in row and pd.notna(row[k]) and not (k in B_KEYS and row[k] == 0):
            lab, fmt = LABELS[k]
            ref = "（參考）" if k in B_KEYS and not (valid.get(k) and k in keys) else ""
            out.append(f"{lab} {fmt.format(row[k])}{ref}")
    return out


def rank(p: Panel, cfg: dict, i: int = -1, rev=None, risk: bool = True, extra=None) -> dict[str, pd.DataFrame]:
    """回傳 {"stock": DataFrame(score+指標), "etf": ...}，已依分數排序（全部合格標的）。
    risk=True：排除處置／注意／全額交割，並套用 params/risk.json 成交值門檻（A7）。"""
    from . import risk as R
    f = features(p, i, rev, extra)
    rc = R.cfg() if risk else {}
    valid = b_valid()
    excl = R.excluded(p.dates[i % len(p.dates)], int(rc.get("notice_days", 1))) if risk else {}
    out = {}
    for kind, pick in (("stock", is_stock), ("etf", lambda c: is_etf(c) and not c.endswith("R"))):
        c = cfg[kind]
        sub = f[[pick(x) for x in f.index]]
        sub = sub[eligible(sub, c.get("filters", {}), excl, rc)]
        sub = sub.assign(score=score(sub, c, valid)).dropna(subset=["score"])
        out[kind] = sub.sort_values("score", ascending=False)
    return out


def sectors(p: Panel, ind: dict[str, str], i: int = -1) -> list[dict]:
    """產業輪動：外資買超金額（億）依產業加總，今日與近5日。"""
    i = i % len(p.dates)
    val = p["fnet"] * p["close"] / 1e8
    d1 = val.iloc[i]
    d5 = val.iloc[max(0, i - 4): i + 1].sum(min_count=1)
    df = pd.DataFrame({"d1": d1, "d5": d5})
    df["industry"] = [ind.get(c) for c in df.index]
    g = df.dropna(subset=["industry"]).groupby("industry")[["d1", "d5"]].sum().round(2)
    g = g.sort_values("d5", ascending=False)
    return [{"industry": k, "net_1d": float(r.d1), "net_5d": float(r.d5)} for k, r in g.iterrows()]
