"""短線建議價位：進場區間、ATR 停利停損、時間出場、訊號出場，附回測勝率／平均報酬／風險報酬比。
規則（數值全在私人 params/advice.json 的 short）：
・進場：訊號日 t 收盤後，t+1 開盤 ≤ 前收×(1+entry_gap) 以開盤價買；否則 entry_wait 日內回測 ma_days 日均線（前一日值）以均線價買；都沒有就放棄
・停損：entry − stop_atr×ATR(atr_days) 與 近 low_days 日低點，stop_mode＝tighter（取較高）／wider（取較低）／atr／low
・停利：entry + tp_atr×ATR 與 entry×(1＋該訊號歷史平均漲幅)，tp_mode＝min／max／atr／hist
・同日同時觸及停損與停利以停損計（保守）；跳空穿越以開盤價成交
・時間出場 hold_days 日（收盤）；訊號出場：外資連賣 ≥ exit_foreign_sell_days 日或評分 < exit_score（收盤）
・歷史平均漲幅＝同類型、同分數級距、在訊號日以前已完成的訊號 hold_days 日後上漲者的平均漲幅（無前視）
・成本：買手續費、賣手續費＋證交稅"""
from __future__ import annotations
import itertools
import math

import numpy as np
import pandas as pd

from ..config import FEE_RATE, TAX_ETF, TAX_STOCK
from ..signals import panel as P
from ..signals.score import rank
from .ind import atr, trade_stats

BUCKETS = [(0, 60), (60, 70), (70, 80), (80, 90), (90, 101)]
GRID_KEYS = ("atr_days", "low_days", "stop_atr", "tp_atr", "hold_days", "stop_mode", "tp_mode")


def bucket(s: float) -> str:
    for lo, hi in BUCKETS:
        if lo <= s < hi:
            return f"{lo}–{min(hi, 100)}"
    return "?"


def score_table(p: P.Panel, cfg: dict, start: int) -> tuple[pd.DataFrame, dict[str, str]]:
    """每日全部合格標的評分（日期 × 代號），供訊號與「評分跌破」出場共用。"""
    rows, kind = {}, {}
    for i in range(start, len(p.dates)):
        r = rank(p, cfg, i)
        day = {}
        for k, df in r.items():
            day.update(df["score"].to_dict())
            kind.update({c: k for c in df.index})
        rows[p.dates[i]] = day
    return pd.DataFrame.from_dict(rows, orient="index").reindex(p.dates), kind


def signals(sc: pd.DataFrame, kind: dict, thr: float, top: dict) -> list[tuple[int, str, float]]:
    """每日各類型前 top 名且分數 ≥ thr → (i, 代號, 分數)。"""
    out = []
    for i, (_, row) in enumerate(sc.iterrows()):
        row = row.dropna()
        if row.empty:
            continue
        for k in ("stock", "etf"):
            sub = row[[kind.get(c) == k for c in row.index]].sort_values(ascending=False).head(top.get(k, 0))
            out += [(i, c, float(s)) for c, s in sub.items() if s >= thr]
    return out


def foreign_streak(fnet: pd.DataFrame) -> pd.DataFrame:
    neg = (fnet.fillna(0) < 0).to_numpy()
    out = np.zeros(neg.shape, dtype=int)
    for t in range(len(neg)):
        out[t] = (out[t - 1] + 1) * neg[t] if t else neg[t]
    return pd.DataFrame(out, index=fnet.index, columns=fnet.columns)


class Arrays:
    """把回測需要的欄位轉成 numpy，加速逐筆模擬。"""

    def __init__(self, p: P.Panel, sc: pd.DataFrame, atr_days: set[int], low_days: set[int], ma_days: int):
        cols = p["close"].columns
        g = lambda k: p[k].reindex(columns=cols)
        self.cols = {c: j for j, c in enumerate(cols)}
        self.c = g("close").to_numpy()
        self.o = g("open").fillna(g("close")).to_numpy()
        self.h = g("high").fillna(g("close")).to_numpy()
        self.l = g("low").fillna(g("close")).to_numpy()
        self.fs = foreign_streak(g("fnet")).to_numpy()
        self.sc = sc.reindex(columns=cols).to_numpy()
        close = g("close")
        self.ma = close.rolling(ma_days, min_periods=ma_days).mean().to_numpy()
        self.atr = {n: atr(g("high"), g("low"), close, n).to_numpy() for n in atr_days}
        lo = g("low").fillna(close)
        self.low = {n: lo.rolling(n, min_periods=1).min().to_numpy() for n in low_days}


def levels(entry: float, a: float, low: float, gain: float | None, q: dict) -> tuple[float, float]:
    s_atr, s_low = entry - q["stop_atr"] * a, low
    if not (s_low < entry):
        s_low = s_atr
    stop = {"tighter": max(s_atr, s_low), "wider": min(s_atr, s_low), "atr": s_atr, "low": s_low}[q["stop_mode"]]
    t_atr = entry + q["tp_atr"] * a
    t_hist = entry * (1 + gain / 100) if gain and gain > 0 else t_atr
    tgt = {"min": min(t_atr, t_hist), "max": max(t_atr, t_hist), "atr": t_atr, "hist": t_hist}[q["tp_mode"]]
    return stop, tgt


def sim_one(A: Arrays, i: int, j: int, gain: float | None, q: dict, tax: float) -> dict | None:
    n = len(A.c)
    prev = A.c[i, j]
    a = A.atr[q["atr_days"]][i, j]
    if np.isnan(prev) or np.isnan(a) or a <= 0:
        return None
    e = e_day = None
    for k in range(1, q["entry_wait"] + 1):
        t = i + k
        if t >= n or np.isnan(A.c[t, j]):
            return None
        if k == 1 and A.o[t, j] <= prev * (1 + q["entry_gap"]):
            e, e_day, how = A.o[t, j], t, "開盤"
            break
        m = A.ma[t - 1, j]
        if not np.isnan(m) and A.l[t, j] <= m:
            e, e_day, how = min(A.o[t, j], m), t, "回測均線"
            break
    if e is None:
        return {"i": i, "skip": True}
    stop, tgt = levels(e, a, A.low[q["low_days"]][i, j], gain, q)
    why = x = None
    for t in range(e_day, min(n, e_day + q["hold_days"])):
        o, h, l, c = A.o[t, j], A.h[t, j], A.l[t, j], A.c[t, j]
        if np.isnan(c):
            continue
        if t > e_day and o <= stop:
            why, x = "停損", o
        elif l <= stop:
            why, x = "停損", stop
        elif t > e_day and o >= tgt:
            why, x = "停利", o
        elif h >= tgt:
            why, x = "停利", tgt
        elif A.fs[t, j] >= q["exit_foreign_sell_days"]:
            why, x = "外資連賣", c
        elif not np.isnan(A.sc[t, j]) and A.sc[t, j] < q["exit_score"]:
            why, x = "評分跌破", c
        elif t - e_day + 1 >= q["hold_days"]:
            why, x = "時間出場", c
        if why:
            break
    if why is None:
        return None  # 資料不足，尚未出場
    ret = (x * (1 - FEE_RATE - tax) / (e * (1 + FEE_RATE)) - 1) * 100
    return {"i": i, "entry": e, "how": how, "stop": stop, "target": tgt, "exit": x, "why": why,
            "days": t - e_day + 1, "ret": ret, "plan_rr": (tgt - e) / (e - stop) if e > stop else None}


def hist_gains(A: Arrays, sigs, kind: dict, hold: int) -> list[float | None]:
    """每筆訊號當時可得的「同類型同級距歷史平均漲幅」（%）。"""
    fwd = []
    for i, c, s in sigs:
        j = A.cols.get(c)
        r = None
        if j is not None and i + hold < len(A.c) and A.c[i, j] > 0:
            r = (A.c[i + hold, j] / A.c[i, j] - 1) * 100
        fwd.append(r)
    order = sorted(range(len(sigs)), key=lambda k: sigs[k][0])
    done: dict[tuple, list[float]] = {}
    pend = sorted(order, key=lambda k: sigs[k][0] + hold)
    out, ptr = [None] * len(sigs), 0
    for k in order:
        i = sigs[k][0]
        while ptr < len(pend) and sigs[pend[ptr]][0] + hold < i:
            m = pend[ptr]
            if fwd[m] is not None and fwd[m] > 0:
                done.setdefault((kind.get(sigs[m][1]), bucket(sigs[m][2])), []).append(fwd[m])
            ptr += 1
        g = done.get((kind.get(sigs[k][1]), bucket(sigs[k][2])))
        out[k] = float(np.mean(g)) if g else None
    return out


def run_combo(A: Arrays, sigs, kind, q: dict) -> list[dict]:
    gains = hist_gains(A, sigs, kind, q["hold_days"])
    out = []
    for (i, c, s), g in zip(sigs, gains):
        j = A.cols.get(c)
        if j is None:
            continue
        tax = TAX_ETF if kind.get(c) == "etf" else TAX_STOCK
        r = sim_one(A, i, j, g, q, tax)
        if r and not r.get("skip"):
            out.append({**r, "code": c, "kind": kind.get(c), "score": s})
    return out


def combos(base: dict, grid: dict) -> list[dict]:
    keys = [k for k in GRID_KEYS if k in grid]
    return [{**base, **dict(zip(keys, v))} for v in itertools.product(*(grid[k] for k in keys))]


def combo_key(q: dict) -> str:
    return "|".join(f"{k}={q[k]}" for k in GRID_KEYS)


def backtest(p: P.Panel, cfg: dict, q0: dict, warmup: int) -> dict:
    sc, kind = score_table(p, cfg, warmup)
    sigs = signals(sc, kind, cfg.get("push_threshold", 0), cfg.get("n", {}))
    grid = q0.get("grid", {})
    allq = combos(q0, grid)
    A = Arrays(p, sc, {q["atr_days"] for q in allq}, {q["low_days"] for q in allq}, q0["ma_days"])
    split = warmup + int((len(p.dates) - warmup) * 0.7)
    res = {"signals": len(sigs), "from": p.dates[warmup], "to": p.dates[-1], "valid_from": p.dates[min(split, len(p.dates) - 1)],
           "grid_keys": [k for k in GRID_KEYS if k in grid], "grid": []}
    base_trades = None
    for q in allq:
        tr = run_combo(A, sigs, kind, q)
        if combo_key(q) == combo_key(q0):
            base_trades = tr
        rets = [t["ret"] for t in tr]
        res["grid"].append({**{k: q[k] for k in GRID_KEYS}, "all": trade_stats(rets),
                            "valid": trade_stats([t["ret"] for t in tr if t["i"] >= split]),
                            "entry_rate": round(len(tr) / max(1, len(sigs)) * 100, 1)})
    if base_trades is None:
        base_trades = run_combo(A, sigs, kind, q0)
    bt = base_trades
    res["base"] = {"all": trade_stats([t["ret"] for t in bt]),
                   "by_kind": {k: trade_stats([t["ret"] for t in bt if t["kind"] == k]) for k in ("stock", "etf")},
                   "by_bucket": {b: trade_stats([t["ret"] for t in bt if bucket(t["score"]) == b])
                                 for b in (f"{lo}–{min(hi, 100)}" for lo, hi in BUCKETS)},
                   "by_exit": {w: trade_stats([t["ret"] for t in bt if t["why"] == w])
                               for w in ("停損", "停利", "外資連賣", "評分跌破", "時間出場")},
                   "by_code": {c: trade_stats([t["ret"] for t in bt if t["code"] == c]) for c in {t["code"] for t in bt}},
                   "hist_gain": {f"{k}|{b}": v for (k, b), v in _gain_now(A, sigs, kind, q0["hold_days"]).items()}}
    return res


def _gain_now(A, sigs, kind, hold) -> dict:
    g: dict[tuple, list[float]] = {}
    for i, c, s in sigs:
        j = A.cols.get(c)
        if j is not None and i + hold < len(A.c) and A.c[i, j] > 0:
            r = (A.c[i + hold, j] / A.c[i, j] - 1) * 100
            if r > 0:
                g.setdefault((kind.get(c), bucket(s)), []).append(r)
    return {k: round(float(np.mean(v)), 2) for k, v in g.items()}


def sizing(px: float, stop: float, industry: str, acct: dict | None, q: dict) -> dict | None:
    """C5 部位大小：固定風險比例 risk_pct（私人 params）÷ 每股風險（進場−ATR 停損）＝建議股數（零股），
    單檔不超過帳戶 max_weight；同產業持股（含本檔）占淨值超過 max_industry_pct 時提示過度集中。"""
    if not acct or not q.get("risk_pct") or px <= stop:
        return None
    eq = acct["equity"]
    sh = math.floor(eq * q["risk_pct"] / (px - stop))
    cap = math.floor(eq * acct.get("max_weight", 1) / px)
    sh = max(0, min(sh, cap))
    same = acct.get("by_industry", {}).get(industry, 0) + sh * px
    warn = industry and q.get("max_industry_pct") and same / eq * 100 > q["max_industry_pct"]
    return {"shares": sh, "amount": round(sh * px), "risk": round(sh * (px - stop)), "equity": round(eq),
            "warn": f"{industry} 產業持股將達 {same / eq * 100:.0f}%，過度集中" if warn else None}


def today(items: list[dict], p: P.Panel, q: dict, bt: dict | None, acct: dict | None = None) -> list[dict]:
    """今日名單每檔建議價位（以最新收盤為參考進場價），附回測統計與給 App 重算用的原始指標。
    B3：附外資持有成本（fcost）與以成本調整的進場價（entry_fcost＝min(進場下緣, 成本×(1＋fcost_buffer))）。"""
    grid = (bt or {}).get("grid", [])
    opts_atr = sorted({q["atr_days"], *q.get("grid", {}).get("atr_days", [])})
    opts_low = sorted({q["low_days"], *q.get("grid", {}).get("low_days", [])})
    close = p["close"]
    ma = close.rolling(q["ma_days"], min_periods=q["ma_days"]).mean().iloc[-1]
    atrs = {n: atr(p["high"], p["low"], close, n).iloc[-1] for n in opts_atr}
    lows = {n: p["low"].fillna(close).rolling(n, min_periods=1).min().iloc[-1] for n in opts_low}
    base = (bt or {}).get("base", {})
    out = []
    for x in items:
        c, kd = x["code"], ("etf" if P.is_etf(x["code"]) else "stock")
        px = x.get("close") or close.iloc[-1].get(c)
        a = atrs[q["atr_days"]].get(c)
        if not px or a is None or pd.isna(a):
            continue
        b = bucket(x["score"])
        gain = base.get("hist_gain", {}).get(f"{kd}|{b}")
        stop, tgt = levels(px, a, lows[q["low_days"]].get(c, px), gain, q)
        m = ma.get(c)
        own = base.get("by_code", {}).get(c, {"n": 0})
        stats = own if own.get("n", 0) >= q["min_code_trades"] else base.get("by_bucket", {}).get(b, {"n": 0})
        num = lambda v: None if v is None or pd.isna(v) else round(float(v), 2)
        fc = (x.get("features") or {}).get("fcost")
        elo = min(px, m) if m and not pd.isna(m) else px
        efc = min(elo, fc * (1 + q["fcost_buffer"])) if fc and q.get("fcost_buffer") is not None else None
        out.append({
            "code": c, "name": x.get("name", ""), "score": x["score"], "kind": kd, "close": num(px),
            "entry_lo": num(min(px, m) if m and not pd.isna(m) else px), "entry_hi": num(px * (1 + q["entry_gap"])),
            "ma": num(m), "stop": num(stop), "target": num(tgt), "plan_rr": num((tgt - px) / (px - stop)) if px > stop else None,
            "hold_days": q["hold_days"], "exit_foreign_sell_days": q["exit_foreign_sell_days"], "exit_score": q["exit_score"],
            "stats": stats, "stats_from": "code" if stats is own else "bucket", "bucket": b,
            "fcost": num(fc), "fcost_gap": num((px / fc - 1) * 100) if fc else None, "entry_fcost": num(efc),
            "size": sizing(px, stop, x.get("industry", ""), acct, q),
            "raw": {"atr": {str(n): num(atrs[n].get(c)) for n in opts_atr},
                    "low": {str(n): num(lows[n].get(c)) for n in opts_low}, "hist_gain": gain}})
    return out


def params_public(q: dict) -> dict:
    return {k: q[k] for k in q if k != "min_code_trades"}
