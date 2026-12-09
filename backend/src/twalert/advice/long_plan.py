"""長線建議：個股（估值百分位分批＋下跌加碼＋基本面轉差減碼，不設停損）、ETF（定期定額＋下跌加碼，跌破長均線才賣）。
數值全在私人 params/advice.json 的 long_stock、long_etf。回測以 Yahoo 還原日線、每月最後交易日判斷估值與基本面。
・勝率＝每筆買進 hold_check_days 個交易日後為正報酬的比例；年化＝現金流年化報酬（XIRR）；最大跌幅＝單位淨值最大回撤"""
from __future__ import annotations
import itertools

import numpy as np
import pandas as pd

from ..config import FEE_RATE, TAX_ETF, TAX_STOCK
from .ind import max_dd, pct_rank, xirr


def asof(s: pd.Series | None, t) -> pd.Series:
    if s is None or s.empty:
        return pd.Series(dtype=float, index=pd.DatetimeIndex([]))
    return s.dropna().loc[:t]


def val_state(t, pe: pd.Series, yld: pd.Series, roe: pd.Series, rev: pd.Series, q: dict) -> dict:
    """月底 t 當下可得資料的估值百分位與基本面狀態。"""
    lo = t - pd.DateOffset(years=q["years"])
    out = {"pe": None, "pe_pct": None, "yld": None, "yld_pct": None}
    for k, s in (("pe", pe), ("yld", yld)):
        h = asof(s, t)
        h = h[h.index > lo]
        if len(h) >= q["min_hist_years"] * 12:
            out[k], out[f"{k}_pct"] = float(h.iloc[-1]), pct_rank(h, float(h.iloc[-1]))
    r = asof(roe, t).tail(3)
    out["roe"] = [round(float(x), 2) for x in r]
    out["roe_down"] = len(r) == 3 and r.iloc[2] < r.iloc[1] < r.iloc[0]
    v = asof(rev, t).tail(q["rev_decline_months"])
    out["rev_yoy"] = [round(float(x), 1) for x in v]
    out["rev_down"] = len(v) == q["rev_decline_months"] and bool((v < 0).all())
    m, pp, yp = q["metric"], out["pe_pct"], out["yld_pct"]
    cheap_pe = pp is not None and pp < q["entry_pct"]
    cheap_y = yp is not None and (100 - yp) < q["entry_pct"]
    out["cheap"] = {"pe": cheap_pe, "yield": cheap_y, "either": cheap_pe or cheap_y}[m] if (pp is not None or yp is not None) else False
    out["expensive"] = (pp is not None and pp >= q["reduce_pct"]) or (m == "yield" and yp is not None and 100 - yp >= q["reduce_pct"])
    out["bad"] = out["roe_down"] or out["rev_down"]
    return out


class Acct:
    """單位淨值帳：買進＝新投入（現金流），賣出所得留作現金。"""

    def __init__(self, tax: float):
        self.sh = self.cash = self.units = 0.0
        self.flows, self.lots, self.nav, self.tax = [], [], [], tax

    def value(self, c):
        return self.sh * c + self.cash

    def _navnow(self, c):
        return self.value(c) / self.units if self.units else 1.0

    def buy(self, t, c, amt, new_money=True):
        if new_money:
            self.units += amt / self._navnow(c)
            self.flows.append((t, -amt))
        else:
            self.cash -= amt
        self.sh += amt / (c * (1 + FEE_RATE))
        self.lots.append((t, c))

    def sell(self, c, frac):
        q = self.sh * frac
        self.sh -= q
        self.cash += q * c * (1 - FEE_RATE - self.tax)

    def mark(self, t, c):
        if self.units:
            self.nav.append((t, self._navnow(c)))

    def result(self, px: pd.Series, check: int) -> dict:
        t, c = px.index[-1], float(px.iloc[-1])
        idx = {d: i for i, d in enumerate(px.index)}
        wins = [px.iloc[idx[d] + check] > p for d, p in self.lots if idx[d] + check < len(px)]
        return {"xirr": xirr(self.flows + [(t, self.value(c))]) if self.flows else None,
                "mdd": max_dd(pd.Series(dict(self.nav))) if self.nav else None,
                "win_rate": round(float(np.mean(wins) * 100), 1) if wins else None, "lots": len(self.lots),
                "invested": round(-sum(v for _, v in self.flows), 2),
                "pnl_pct": round((self.value(c) / -sum(v for _, v in self.flows) - 1) * 100, 2) if self.flows else None}


def month_ends(idx: pd.Index, first: bool = False) -> set:
    s = pd.Series(idx, index=idx)
    g = s.groupby([idx.year, idx.month])
    return set(pd.DatetimeIndex((g.min() if first else g.max()).to_numpy()))


def sim_stock(px: pd.Series, pe, yld, roe, rev, q: dict) -> dict:
    a, me = Acct(TAX_STOCK), month_ends(px.index)
    hi = px.rolling(q["high_days"], min_periods=1).max()
    batches, last_b, dips, st, reduces = 0, None, set(), {"bad": False}, 0
    for t, c in px.items():
        if t in me:
            st = val_state(t, pe, yld, roe, rev, q)
            if a.sh > 0 and (st["bad"] or st["expensive"]):
                a.sell(c, q["reduce_frac"])
                batches, dips, reduces = 0, set(), reduces + 1
            elif st["cheap"] and batches < q["n_batches"] and \
                    (last_b is None or (t - last_b).days >= q["batch_gap_months"] * 30 - 5):
                a.buy(t, c, 1.0)
                batches, last_b = batches + 1, t
        if a.sh > 0 and not st["bad"]:
            for k, d in enumerate(q["dips"]):
                if k not in dips and c <= hi[t] * (1 - d):
                    a.buy(t, c, q["dip_mult"])
                    dips.add(k)
        a.mark(t, c)
    return {**a.result(px, q["hold_check_days"]), "reduces": reduces}


def sim_etf(px: pd.Series, q: dict, variant: str) -> dict:
    """variant：dca（純定期定額）／dip（＋下跌加碼）／ma（＋跌破長均線賣出、站回買回）。"""
    a = Acct(TAX_ETF)
    hi = px.rolling(q["high_days"], min_periods=1).max()
    ma = px.rolling(q["ma_days"], min_periods=q["ma_days"]).mean()
    first = month_ends(px.index, first=True)
    dips, paused, sells = set(), False, 0
    for t, c in px.items():
        if c >= hi[t]:
            dips = set()
        if variant == "ma" and not np.isnan(ma[t]):
            if not paused and a.sh > 0 and c < ma[t] * (1 - q["ma_buffer"]):
                a.sell(c, q["ma_sell_frac"])
                paused, sells = True, sells + 1
            elif paused and c > ma[t]:
                if a.cash > 0:
                    a.buy(t, c, a.cash, new_money=False)
                paused = False
        if t in first:
            if paused:
                a.units += 1.0 / a._navnow(c)
                a.flows.append((t, -1.0))
                a.cash += 1.0
            else:
                a.buy(t, c, 1.0)
        if variant in ("dip", "ma") and a.sh > 0 and not paused:
            for k, d in enumerate(q["dips"]):
                if k not in dips and c <= hi[t] * (1 - d):
                    a.buy(t, c, q["dip_mult"])
                    dips.add(k)
        a.mark(t, c)
    return {**a.result(px, q["hold_check_days"]), "ma_sells": sells}


def agg(rs: list[dict]) -> dict:
    g = lambda k: [r[k] for r in rs if r.get(k) is not None]
    med = lambda k: round(float(np.median(g(k))), 2) if g(k) else None
    return {"n": len(rs), "xirr_median": med("xirr"), "xirr_mean": round(float(np.mean(g("xirr"))), 2) if g("xirr") else None,
            "win_rate": med("win_rate"), "mdd_median": med("mdd"), "mdd_worst": min(g("mdd")) if g("mdd") else None,
            "profitable": round(float(np.mean([r["pnl_pct"] > 0 for r in rs if r.get("pnl_pct") is not None]) * 100), 1)
            if g("pnl_pct") else None}


def grid_combos(q: dict, keys: tuple) -> list[dict]:
    g = q.get("grid", {})
    ks = [k for k in keys if k in g]
    return [{**q, **dict(zip(ks, v))} for v in itertools.product(*(g[k] for k in ks))] or [q]


STOCK_GRID = ("years", "entry_pct", "n_batches", "reduce_pct")
ETF_GRID = ("ma_days", "dip_mult")


def stock_plan(code: str, name: str, close: float, px: pd.Series | None, st: dict, pe_h: pd.Series, yld_h: pd.Series,
               q: dict, own: dict | None) -> dict:
    """今日長線個股建議：估值價位帶、分批、加碼價、減碼條件（App 依 raw 可用自訂參數重算）。"""
    eps = close / st["pe"] if st.get("pe") else None
    dps = close * st["yld"] / 100 if st.get("yld") else None
    qs = list(range(0, 101, 5))
    raw = {"eps_ttm": eps, "dps": dps, "pe_q": {}, "yld_q": {}}
    for y in sorted({q["years"], *q.get("grid", {}).get("years", [])}):
        for k, h in (("pe_q", pe_h), ("yld_q", yld_h)):
            h = h[h.index > h.index[-1] - pd.DateOffset(years=y)] if len(h) else h
            raw[k][str(y)] = [round(float(np.percentile(h, x)), 2) for x in qs] if len(h) >= q["min_hist_years"] * 12 else None
    pq = raw["pe_q"].get(str(q["years"]))
    yq = raw["yld_q"].get(str(q["years"]))
    entry_px = round(eps * pq[q["entry_pct"] // 5], 2) if eps and pq else None
    if dps and yq and q["metric"] != "pe":
        y_px = round(dps / (yq[(100 - q["entry_pct"]) // 5] / 100), 2)
        entry_px = y_px if entry_px is None else (max if q["metric"] == "either" else min)(entry_px, y_px)
    reduce_px = round(eps * pq[q["reduce_pct"] // 5], 2) if eps and pq else None
    hi = float(px.tail(q["high_days"]).max()) / float(px.iloc[-1]) * close if px is not None and len(px) else None
    return {"code": code, "name": name, "close": close, **{k: st.get(k) for k in ("pe", "pe_pct", "yld", "yld_pct", "roe", "rev_yoy")},
            "cheap": st.get("cheap"), "bad": st.get("bad"), "roe_down": st.get("roe_down"), "rev_down": st.get("rev_down"),
            "expensive": st.get("expensive"), "entry_below": entry_px, "reduce_above": reduce_px,
            "n_batches": q["n_batches"], "batch_gap_months": q["batch_gap_months"], "high": None if hi is None else round(hi, 2),
            "dip_prices": [round(hi * (1 - d), 2) for d in q["dips"]] if hi else [], "dips": q["dips"],
            "action": ("減碼" if st.get("bad") or st.get("expensive") else "分批進場" if st.get("cheap") else "等待"),
            "stats": own, "raw": raw}


def etf_plan(code: str, name: str, close: float, px: pd.Series, q: dict, own: dict | None) -> dict:
    r = close / float(px.iloc[-1]) if len(px) else 1.0
    ma = {str(n): round(float(px.tail(n).mean()) * r, 2) for n in sorted({q["ma_days"], *q.get("grid", {}).get("ma_days", [])})
          if len(px) >= n}
    hi = round(float(px.tail(q["high_days"]).max()) * r, 2) if len(px) else None
    m = ma.get(str(q["ma_days"]))
    below = m is not None and close < m * (1 - q["ma_buffer"])
    return {"code": code, "name": name, "close": close, "ma": m, "ma_days": q["ma_days"], "below_ma": below, "high": hi,
            "dip_prices": [round(hi * (1 - d), 2) for d in q["dips"]] if hi else [], "dips": q["dips"], "dip_mult": q["dip_mult"],
            "action": "跌破長均線：建議賣出／暫停扣款" if below else "持續定期定額",
            "stats": own, "raw": {"ma": ma}}
