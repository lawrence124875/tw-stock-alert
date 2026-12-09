"""C1 全市場每日評分（約 1,800 檔）＋建議進出場價，按產業打包寫 Firestore（每產業一份文件＋一份搜尋索引）。
C2 題材與產業排行：題材內外資＋投信買超加總、資金流入是否加速、相對大盤強弱；每題材前 N 名（套流動性門檻）。
・twsa_market/_index：[代號, 名稱, 產業, 分數]（App 探索頁搜尋）
・twsa_market/<產業>：該產業每檔分數、理由、建議價、題材
・twsa_lists/themes：題材熱度排行與成員；twsa_lists/industries：產業排行"""
from __future__ import annotations
import re

import numpy as np
import pandas as pd

from .. import history as H
from ..advice.ind import atr
from ..data import store
from . import panel as P
from . import risk as R
from . import score as S
from . import themes as T


def all_scores(p: P.Panel, cfg: dict, rev, extra) -> pd.DataFrame:
    """全部個股／ETF 都算分（不套篩選），另標可否列入名單與排除原因。"""
    f = S.features(p, -1, rev, extra)
    valid = S.b_valid()
    rc = R.cfg()
    excl = R.excluded(p.dates[-1], int(rc.get("notice_days", 1)))
    parts = []
    for kind, pick in (("stock", P.is_stock), ("etf", P.is_etf)):
        sub = f[[pick(x) for x in f.index]].copy()
        if sub.empty:
            continue
        c = cfg[kind]
        sub["score"] = S.score(sub, c, valid)
        sub["kind"] = kind
        ok = S.eligible(sub, c.get("filters", {}), excl, rc)
        sub["eligible"] = ok
        sub["reason"] = [excl.get(x) or ("" if ok[x] else "未達流動性／篩選條件") for x in sub.index]
        parts.append(sub)
    return pd.concat(parts) if parts else pd.DataFrame()


def levels(p: P.Panel, q: dict) -> pd.DataFrame:
    """建議進出場價（短線 ATR 規則，數值取私人 params/advice.json short）。"""
    close = p["close"]
    a = atr(p["high"], p["low"], close, q["atr_days"]).iloc[-1]
    ma = close.rolling(q["ma_days"], min_periods=q["ma_days"]).mean().iloc[-1]
    low = p["low"].fillna(close).rolling(q["low_days"], min_periods=1).min().iloc[-1]
    px = close.iloc[-1]
    stop_atr = px - q["stop_atr"] * a
    stop = np.maximum(stop_atr, low) if q.get("stop_mode") == "tighter" else np.minimum(stop_atr, low)
    return pd.DataFrame({"entry": np.minimum(px, ma.fillna(px)), "stop": stop, "target": px + q["tp_atr"] * a})


def _id(s: str) -> str:
    return re.sub(r"[/\s.]", "_", s or "其他")[:100]


def build(out: dict, cfg: dict) -> dict:
    p, ind = out["_panel"], out["_ind"]
    from ..bfactor import matrices as X
    df = all_scores(p, cfg, P.revenue_yoy(out["date"]), {"big_chg": X.big_chg_latest(out["date"])})
    q = ((H.params("advice") or {}).get("short")) or {}
    lv = levels(p, q) if q else pd.DataFrame()
    num = lambda v: None if v is None or pd.isna(v) else round(float(v), 2)  # noqa: E731
    groups: dict[str, list] = {}
    index = []
    for code, r in df.sort_values("score", ascending=False).iterrows():
        if pd.isna(r["score"]):
            continue
        industry = ind.get(code) or ("ETF" if r["kind"] == "etf" else "其他")
        keys = list(cfg[r["kind"]]["features"])
        it = {"code": code, "name": p.names.get(code, ""), "score": float(r["score"]), "kind": r["kind"],
              "close": num(r["close"]), "value20": num(r.get("value20")), "eligible": bool(r["eligible"]),
              "reason": r["reason"], "details": S.details(r, keys)[:5], "themes": T.tags(code),
              "fcost": num(r.get("fcost")), "fcost_gap": num(r.get("fcost_gap"))}
        if code in lv.index:
            it.update({k: num(lv.at[code, k]) for k in ("entry", "stop", "target")})
        groups.setdefault(industry, []).append(it)
        index.append([code, it["name"], industry, it["score"]])
    res = {"date": out["date"], "n": len(index), "industries": sorted(groups)}
    db = store.firestore()
    if db is not None:
        c = db.collection(store.col("market"))
        c.document("_index").set({"date": out["date"], "rows": [",".join(map(str, x)) for x in index]})
        for k, items in groups.items():
            c.document(_id(k)).set({"date": out["date"], "industry": k, "items": items})
    H.write_json("signals/market/summary.json", {**res, "by_industry": {k: len(v) for k, v in groups.items()}})
    res["themes"] = themes(p, df, out["date"])
    return res


def themes(p: P.Panel, df: pd.DataFrame, ymd: str) -> dict | None:
    """C2 題材熱度：近 5 日外資＋投信買超金額（億）、加速＝近 5 日 − 前 5 日、相對大盤＝成員 20 日平均漲幅 − 0050。"""
    th = T.load()
    if not th:
        return None
    cfg = (H.params("themes") or {}).get("rank", {})
    top = int(cfg.get("top", 10))
    rc = R.cfg()
    close, fnet, tnet = p["close"], p["fnet"].fillna(0), p["tnet"].fillna(0) if not p["tnet"].empty else 0
    flow = (fnet + tnet) * close / 1e8
    r20 = (close.iloc[-1] / close.iloc[-21] - 1) * 100 if len(close) > 21 else pd.Series(dtype=float)
    bench = r20.get("0050")
    rows = []
    for name, t in th.items():
        codes = [c for c in dict.fromkeys(list(map(str, t.get("core", []))) + list(map(str, t.get("edge", [])))) if c in close]
        if not codes:
            continue
        f5 = float(flow[codes].iloc[-5:].sum().sum())
        f5p = float(flow[codes].iloc[-10:-5].sum().sum())
        rs = float(r20.reindex(codes).mean() - bench) if bench is not None and len(r20) else None
        mem = []
        for c in codes:
            r = df.loc[c] if c in df.index else None
            if r is None or pd.isna(r["score"]):
                continue
            if rc.get("min_value20") is not None and (pd.isna(r.get("value20")) or r["value20"] < rc["min_value20"]):
                continue
            mem.append({"code": c, "name": p.names.get(c, ""), "score": float(r["score"]),
                        "role": "主業" if c in map(str, t.get("core", [])) else "沾邊",
                        "flow5": round(float(flow[c].iloc[-5:].sum()), 2), "ret20": None if c not in r20 or pd.isna(r20[c]) else round(float(r20[c]), 2)})
        mem.sort(key=lambda x: -x["score"])
        rows.append({"theme": name, "early": bool(t.get("early")), "flow5": round(f5, 2), "flow_prev5": round(f5p, 2),
                     "accel": round(f5 - f5p, 2), "rel_strength": None if rs is None or np.isnan(rs) else round(rs, 2),
                     "members": mem[:top], "n": len(codes)})
    rows.sort(key=lambda x: -x["flow5"])
    out = {"date": ymd, "top": top, "themes": rows}
    H.write_json("signals/themes/latest.json", out)
    db = store.firestore()
    if db is not None:
        db.collection(store.col("lists")).document("themes").set(out)
    return out
