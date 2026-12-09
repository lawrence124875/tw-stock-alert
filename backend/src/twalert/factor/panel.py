"""讀 factor/panel/*.parquet → 日期×代號矩陣，並計算各因子分數。
防偏差：
・存活者偏差：面板是每日全市場快照，之後下市的股票照樣在當時的名單內；下市後價格停在最後成交價。
・偷看未來：月營收一律於「次月 11 日」起才可用（法定 10 日前公布）；季報一律於法定期限後才可用
  （Q1→6/1、Q2→9/1、Q3→12/1、年報→次年 4/1，比一般公司與金融業期限都晚）。
・訊號日 t 收盤後計算，t+1 收盤才進場。"""
from __future__ import annotations
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

BENCH = "0050"
FIN_AVAIL = {1: (0, 6, 1), 2: (0, 9, 1), 3: (0, 12, 1), 4: (1, 4, 1)}  # 季 → (年偏移, 月, 日)
REV_AVAIL_DAY = 11


@dataclass
class Panel:
    dates: pd.DatetimeIndex
    close: pd.DataFrame      # 原始收盤（未成交 NaN）
    adj: pd.DataFrame        # 還原指數（含除權息），上市前 NaN、下市後持平
    value: pd.DataFrame      # 成交金額
    fnet: pd.DataFrame
    tnet: pd.DataFrame
    fhold: pd.DataFrame
    last: pd.Series          # 各代號最後成交日位置
    revenue: pd.DataFrame | None = None
    fin: pd.DataFrame | None = None
    cache: dict = field(default_factory=dict)

    @property
    def traded(self) -> pd.DataFrame:
        return self.close.notna()


def clean_ret(close: pd.DataFrame, ret: pd.DataFrame, limit: float = 0.105) -> pd.DataFrame:
    """以官方漲跌價差回推的日報酬；不比價（X）或異常值改用前收盤推算，仍異常則視為 0。"""
    prev = close.ffill().shift(1)
    raw = close / prev - 1
    r = ret.where(ret.abs() <= limit)
    r = r.fillna(raw.where(raw.abs() <= limit))
    return r.where(close.notna(), 0.0).fillna(0.0)


def build(daily: pd.DataFrame, revenue: pd.DataFrame | None = None, fin: pd.DataFrame | None = None,
          exright: pd.DataFrame | None = None) -> Panel:
    d = daily.drop_duplicates(["date", "code"], keep="last")
    pv = lambda c: d.pivot(index="date", columns="code", values=c).sort_index()  # noqa: E731
    close = pv("close").astype("float64")
    close = close.where(close > 0)
    ret0 = pv("ret").astype("float64").reindex_like(close)
    if exright is not None and len(exright):
        # 除權息日：報酬改以除權息參考價計算（含股利）
        ex = exright.drop_duplicates(["date", "code"], keep="last")
        ex = ex[ex["code"].isin(close.columns) & ex["date"].isin(close.index)]
        ref = ex.pivot(index="date", columns="code", values="ref").reindex_like(close)
        ret0 = (close / ref - 1).where(ref.notna(), ret0)
    ret = clean_ret(close, ret0)
    listed = close.notna().cummax()
    adj = (1 + ret).cumprod().where(listed)
    value = pv("value").reindex_like(close).where(close.notna(), 0.0).where(listed)
    fnet = pv("fnet").reindex_like(close).fillna(0.0).where(listed)
    tnet = pv("tnet").reindex_like(close).fillna(0.0).where(listed)
    fhold = pv("fhold").reindex_like(close).ffill(limit=5)
    pos = np.arange(len(close))
    last = close.notna().apply(lambda s: pos[s.values].max() if s.any() else -1)
    return Panel(close.index, close, adj, value, fnet, tnet, fhold, last, revenue, fin)


def load(root: Path) -> Panel:
    p = root / "factor" / "panel"
    rd = lambda pat: pd.concat([pd.read_parquet(x) for x in sorted(p.glob(pat))], ignore_index=True) \
        if list(p.glob(pat)) else None  # noqa: E731
    return build(rd("daily_*.parquet"), rd("revenue_*.parquet"), rd("fin_*.parquet"), rd("exright_*.parquet"))


# ---------- 公布日對齊 ----------
def _asof(p: Panel, tab: pd.DataFrame, max_age_days: int) -> pd.DataFrame:
    """tab: index=可用日, columns=代號 → 對齊交易日（只用可用日 ≤ 當日的最新一筆，太舊不用）。"""
    tab = tab.sort_index()
    tab = tab[~tab.index.duplicated(keep="last")]
    idx = p.dates.union(tab.index)
    out = tab.reindex(idx).ffill()
    age = pd.Series(tab.index, index=tab.index).reindex(idx).ffill()
    stale = (pd.Series(idx, index=idx) - age).dt.days > max_age_days
    out.loc[stale.values] = np.nan
    return out.reindex(p.dates).reindex(columns=p.close.columns)


def rev_avail(ym: pd.Series) -> pd.Series:
    y, m = ym // 100, ym % 100
    y2, m2 = y + (m == 12), m % 12 + 1
    return pd.to_datetime(pd.DataFrame({"year": y2, "month": m2, "day": REV_AVAIL_DAY}))


def revenue_yoy(p: Panel, months: int) -> pd.DataFrame:
    r = p.revenue.copy()
    r = r[r["code"].isin(p.close.columns)]
    rev = r.pivot(index="ym", columns="code", values="rev").sort_index()
    ly = r.pivot(index="ym", columns="code", values="rev_ly").reindex_like(rev)
    # 連續月份才相加
    full = pd.Index(sorted({y * 100 + m for y in range(rev.index.min() // 100, rev.index.max() // 100 + 1)
                            for m in range(1, 13)}))
    full = full[(full >= rev.index.min()) & (full <= rev.index.max())]
    rev, ly = rev.reindex(full), ly.reindex(full)
    s, sl = rev.rolling(months, min_periods=months).sum(), ly.rolling(months, min_periods=months).sum()
    yoy = (s / sl.where(sl > 0) - 1)
    yoy.index = rev_avail(pd.Series(full, index=full)).values
    return _asof(p, yoy, 75)


def fin_avail(year: pd.Series, season: pd.Series) -> pd.Series:
    o = season.map(lambda s: FIN_AVAIL[int(s)])
    return pd.to_datetime(pd.DataFrame({"year": year + o.map(lambda x: x[0]), "month": o.map(lambda x: x[1]),
                                        "day": o.map(lambda x: x[2])}))


def roe_ttm(fin: pd.DataFrame) -> pd.DataFrame:
    """回傳 (year, season, code, roe) ；roe = 近四季歸屬母公司淨利 / 平均權益（%）。"""
    f = fin.dropna(subset=["code"]).copy()
    f["k"] = f["year"] * 4 + f["season"] - 1
    f = f.sort_values(["code", "k"])
    g = f.groupby("code")
    prev_ytd = g["ni_ytd"].shift(1)
    prev_k = g["k"].shift(1)
    q = np.where(f["season"] == 1, f["ni_ytd"],
                 np.where(prev_k == f["k"] - 1, f["ni_ytd"] - prev_ytd, np.nan))
    f["q"] = q
    f = f.set_index(["code", "k"])
    out = []
    for code, df in f.groupby(level=0):
        df = df.droplevel(0)
        df = df.reindex(range(int(df.index.min()), int(df.index.max()) + 1))
        ttm = df["q"].rolling(4, min_periods=4).sum()
        eq = df["equity"]
        avg = (eq + eq.shift(4)) / 2
        avg = avg.fillna(eq)
        roe = ttm / avg.where(avg > 0) * 100
        o = pd.DataFrame({"roe": roe, "year": df.index // 4, "season": df.index % 4 + 1}).dropna()
        out.append(o.assign(code=code))
    return pd.concat(out, ignore_index=True) if out else pd.DataFrame(columns=["roe", "year", "season", "code"])


def roe_matrix(p: Panel) -> pd.DataFrame:
    if "roe" not in p.cache:
        r = roe_ttm(p.fin)
        r["avail"] = fin_avail(r["year"].astype(int), r["season"].astype(int)).values
        tab = r.pivot_table(index="avail", columns="code", values="roe", aggfunc="last")
        p.cache["roe"] = _asof(p, tab, 200)
        r = r.sort_values(["code", "year", "season"])
        r["d4"] = r["roe"] - r.groupby("code")["roe"].shift(4)
        p.cache["roe_d4"] = _asof(p, r.pivot_table(index="avail", columns="code", values="d4", aggfunc="last"), 200)
    return p.cache["roe"]


# ---------- 因子 ----------
def factor(p: Panel, name: str, prm: dict) -> pd.DataFrame:
    key = (name, tuple(sorted(prm.items())))
    if key in p.cache:
        return p.cache[key]
    L = prm.get("L")
    if name in ("foreign", "trust"):
        net = p.fnet if name == "foreign" else p.tnet
        amt = (net * p.close.ffill()).rolling(L, min_periods=L).sum()
        out = amt / p.value.rolling(L, min_periods=L).sum().where(lambda x: x > 0)
    elif name == "fhold":
        out = p.fhold - p.fhold.shift(L)
    elif name == "momentum":
        skip = prm["skip"]
        out = p.adj.shift(skip) / p.adj.shift(L) - 1
    elif name == "revenue":
        out = revenue_yoy(p, L)
    elif name == "roe":
        out = roe_matrix(p)
        if prm.get("mode") == "improving":
            out = out.where(p.cache["roe_d4"] > 0)
    else:
        raise KeyError(name)
    p.cache[key] = out
    return out


def adv(p: Panel, days: int) -> pd.DataFrame:
    k = ("adv", days)
    if k not in p.cache:
        p.cache[k] = p.value.rolling(days, min_periods=max(1, int(days * 0.75))).mean()
    return p.cache[k]
