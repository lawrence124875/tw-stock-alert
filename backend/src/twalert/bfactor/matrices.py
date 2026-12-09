"""B 新因子：在「日期 × 代號」矩陣上計算（回測用十年因子面板，與每日評分同一套定義）。
・fcost_gap（B3）：外資持有成本＝最近一段外資連續買超期間的加權均價；值＝現價距成本 %
・rev_fbuy（B4）：月營收年增率，僅在近 5 日外資買超時有值（其餘 0）
・fx_fbuy（B5）：近 5 日新台幣升值 %，僅在近 5 日外資買超時有值（其餘 0）
・margin_chg（B2）：近 5 日融資餘額變化占同期成交量 %
・big_chg（B2）：集保 400 張以上大戶持股比例週變化（百分點）"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .. import history as H
from ..data.guard import to_num
from ..signals import panel as SP


def foreign_cost(fnet: pd.DataFrame, close: pd.DataFrame) -> pd.DataFrame:
    """逐日：外資連買期間（fnet>0 連續日）累計 Σ買超股數×收盤 ÷ Σ買超股數；連買中斷後沿用上一段成本，直到新一段開始。"""
    fnet = fnet.reindex(index=close.index, columns=close.columns)  # 欄位（代號）可能不一致
    f = fnet.fillna(0).to_numpy(float)
    c = close.ffill().to_numpy(float)
    val = np.zeros(f.shape[1])
    sh = np.zeros(f.shape[1])
    cost = np.full(f.shape[1], np.nan)
    prev_pos = np.zeros(f.shape[1], bool)
    out = np.full(f.shape, np.nan)
    for i in range(len(f)):
        pos = (f[i] > 0) & np.isfinite(c[i])
        start = pos & ~prev_pos
        val[start], sh[start] = 0.0, 0.0
        val[pos] += f[i][pos] * c[i][pos]
        sh[pos] += f[i][pos]
        cost = np.where(pos & (sh > 0), val / np.where(sh > 0, sh, 1), cost)
        out[i] = cost
        prev_pos = pos
    return pd.DataFrame(out, index=fnet.index, columns=fnet.columns)


def fcost_gap(fnet: pd.DataFrame, close: pd.DataFrame) -> pd.DataFrame:  # 對齊 close
    return (close / foreign_cost(fnet, close) - 1) * 100


def fbuy5(fnet: pd.DataFrame) -> pd.DataFrame:
    return fnet.rolling(5, min_periods=1).sum() > 0


def rev_fbuy(yoy_pct: pd.DataFrame, fnet: pd.DataFrame) -> pd.DataFrame:
    return yoy_pct.where(fbuy5(fnet), 0.0)


def fx_fbuy(fx: pd.Series, fnet: pd.DataFrame) -> pd.DataFrame:
    """fx：美元/新台幣；升值＝匯率下降。"""
    app = -(fx / fx.shift(5) - 1) * 100
    m = pd.DataFrame(np.repeat(app.reindex(fnet.index).to_numpy()[:, None], fnet.shape[1], 1), index=fnet.index, columns=fnet.columns)
    return m.where(fbuy5(fnet), 0.0)


# ---------- 原始檔 → 時間序列（回補後才有十年） ----------
def series_fx(dates: list[str]) -> pd.Series:
    return pd.Series({d: SP._fx(d) for d in dates}, dtype=float)


def series_fut(dates: list[str]) -> pd.Series:
    return pd.Series({d: SP._fut(d) for d in dates}, dtype=float)


def margin_day(ymd: str) -> dict[str, float]:
    """融資餘額（張）：上市 MI_MARGN「今日餘額_1」（融資）、上櫃「資餘額」。"""
    out = {}
    for r in H.load("twse_margin", ymd):
        if (v := to_num(r.get("今日餘額_1"))) is not None:
            out[SP.code_of(r)] = v
    for r in H.load("tpex_margin", ymd):
        if (v := to_num(r.get("資餘額"))) is not None:
            out[SP.code_of(r)] = v
    return out


def margin_matrix(dates: list[str]) -> pd.DataFrame:
    return pd.DataFrame({d: margin_day(d) for d in dates}).T.reindex(dates).astype(float)


def margin_chg(margin: pd.DataFrame, vol_shares: pd.DataFrame) -> pd.DataFrame:
    v5 = vol_shares.rolling(5, min_periods=3).sum()
    return (margin - margin.shift(5)) * 1000 / v5.where(v5 > 0) * 100


def tdcc_weeks(upto: str) -> pd.DataFrame:
    """集保週資料：index＝資料日期，columns＝代號，值＝400 張以上持股 %。"""
    rec = {}
    for d in H.dates("tdcc", upto):
        for r in H.load("tdcc", d):
            dt = str(r.get("資料日期", "")).strip()
            if dt and (v := to_num(r.get("pct400"))) is not None:
                rec.setdefault(dt, {})[str(r.get("代號", "")).strip()] = v
    return pd.DataFrame(rec).T.sort_index().astype(float) if rec else pd.DataFrame()


def big_chg_latest(upto: str) -> dict[str, float]:
    w = tdcc_weeks(upto)
    if len(w) < 2:
        return {}
    return (w.iloc[-1] - w.iloc[-2]).dropna().round(3).to_dict()
