"""把每日原始檔整理成「日期 × 代號」的表格，供評分、回測共用。"""
from __future__ import annotations
from dataclasses import dataclass, field

import pandas as pd

from .. import history as H
from ..data.guard import to_num


def code_of(r: dict) -> str:
    return str(r.get("證券代號") or r.get("代號") or r.get("股票代號") or "").strip()


def is_etf(code: str) -> bool:
    return code.startswith("00")


def is_stock(code: str) -> bool:
    return len(code) == 4 and code.isdigit() and not code.startswith("0")


def _first(r: dict, *keys):
    for k in keys:
        if k in r and (v := to_num(r[k])) is not None:
            return v
    return None


def day_rows(ymd: str) -> dict[str, dict]:
    """單日合併：收盤、量、外資/投信買賣超（股）、發行股數（ETF 受益權單位）、借券餘額。"""
    out: dict[str, dict] = {}

    def put(code, **kv):
        if code:
            out.setdefault(code, {}).update({k: v for k, v in kv.items() if v is not None})

    for r in H.load("twse_price", ymd):
        put(code_of(r), name=str(r.get("證券名稱", "")).strip(), mkt="上市",
            close=_first(r, "收盤價"), open=_first(r, "開盤價"), high=_first(r, "最高價"),
            low=_first(r, "最低價"), vol=_first(r, "成交股數"))
    for r in H.load("tpex_price", ymd):
        c = code_of(r)
        if not (is_stock(c) or is_etf(c)):
            continue
        put(c, name=str(r.get("名稱", "")).strip(), mkt="上櫃", close=_first(r, "收盤"),
            open=_first(r, "開盤"), high=_first(r, "最高"), low=_first(r, "最低"),
            vol=_first(r, "成交股數"), units=_first(r, "發行股數"))
    for r in H.load("twse_insti", ymd):
        put(code_of(r), fnet=_first(r, "外陸資買賣超股數(不含外資自營商)", "外資買賣超股數"),
            tnet=_first(r, "投信買賣超股數"))
    for r in H.load("tpex_insti", ymd):
        put(code_of(r), fnet=_first(r, "買賣超股數"))
    for r in H.load("twse_foreign_hold", ymd):
        put(code_of(r), units=_first(r, "發行股數"), fhold=_first(r, "全體外資及陸資持股比率"))
    for r in H.load("twse_sbl", ymd):
        put(code_of(r), sbl=_first(r, "當日餘額"), sbl_prev=_first(r, "前日餘額"))
    for r in H.load("tpex_sbl", ymd):  # 重複欄名：最後一組（借券賣出）保留原名
        put(code_of(r), sbl=_first(r, "當日餘額"), sbl_prev=_first(r, "前日餘額"))
    for r in H.load("tpex_foreign_hold", ymd):
        put(code_of(r), fhold=_first(r, "僑外資及陸資持股比率(E=C/A)"))
    for r in H.load("twse_margin", ymd):  # 融資餘額（張）：上市「今日餘額_1」＝融資
        put(code_of(r), margin=_first(r, "今日餘額_1"))
    for r in H.load("tpex_margin", ymd):
        put(code_of(r), margin=_first(r, "資餘額"))
    return out


@dataclass
class Panel:
    dates: list[str]
    names: dict[str, str]
    mkt: dict[str, str]
    t: dict[str, pd.DataFrame] = field(default_factory=dict)  # 欄位 → DataFrame(index=日期, columns=代號)
    fx: pd.Series | None = None       # 美元/新台幣
    fut_oi: pd.Series | None = None   # 外資台指期未平倉淨口數

    def __getitem__(self, k) -> pd.DataFrame:
        return self.t.get(k, pd.DataFrame(index=self.dates))


FIELDS = ("close", "open", "high", "low", "vol", "fnet", "tnet", "units", "fhold", "sbl", "sbl_prev", "margin")


def build(ymds: list[str]) -> Panel:
    names, mkt, recs = {}, {}, {f: {} for f in FIELDS}
    for d in ymds:
        rows = day_rows(d)
        for c, r in rows.items():
            if r.get("name"):
                names[c] = r["name"]
            if r.get("mkt"):
                mkt[c] = r["mkt"]
            for f in FIELDS:
                if f in r:
                    recs[f].setdefault(d, {})[c] = r[f]
    p = Panel(list(ymds), names, mkt)
    for f in FIELDS:
        p.t[f] = pd.DataFrame.from_dict(recs[f], orient="index").reindex(ymds).astype(float)
    p.fx = pd.Series({d: _fx(d) for d in ymds}, dtype=float)
    p.fut_oi = pd.Series({d: _fut(d) for d in ymds}, dtype=float)
    return p


def _fx(ymd):
    rows = H.load("fx", ymd)
    return _first(rows[0], "美元／新台幣") if rows else None


def _fut(ymd):
    for r in H.load("taifex_fut_insti", ymd):
        if "外資" in str(r.get("身份別", "")):
            return _first(r, "多空未平倉口數淨額")
    return None


def trading_days(upto: str, n: int) -> list[str]:
    ds = H.dates("twse_price", upto)
    return ds[-n:]


def industries(upto: str) -> dict[str, str]:
    m = {}
    for src in ("twse_revenue", "tpex_revenue", "twse_eps"):
        _, rows = H.latest(src, upto)
        for r in rows:
            c = str(r.get("公司代號", "")).strip()
            if c and r.get("產業別") and c not in m:
                m[c] = str(r["產業別"]).strip()
    return m


def revenue_yoy(upto: str) -> dict[str, float]:
    m = {}
    for src in ("twse_revenue", "tpex_revenue"):
        _, rows = H.latest(src, upto)
        for r in rows:
            v = to_num(r.get("營業收入-去年同月增減(%)"))
            if v is not None:
                m[str(r.get("公司代號", "")).strip()] = v
    return m
