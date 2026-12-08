"""Yahoo Finance 日線（盤後收盤，含還原權值）。雲端工作環境連不到，實測走 Actions。"""
from __future__ import annotations
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pandas as pd

from .data.http import get

URL = "https://query2.finance.yahoo.com/v8/finance/chart/{sym}"
SYMBOLS = {"0050": "0050.TW", "00631L": "00631L.TW", "TAIEX": "^TWII", "SP500": "^GSPC"}


def parse_chart(j: dict) -> pd.DataFrame:
    """chart API JSON → DataFrame(index=交易所當地日期, cols=close, adj)。"""
    res = (j.get("chart") or {}).get("result") or []
    if not res or not res[0].get("timestamp"):
        return pd.DataFrame(columns=["close", "adj"])
    r = res[0]
    tz = ZoneInfo(r["meta"].get("exchangeTimezoneName") or "UTC")
    days = [datetime.fromtimestamp(t, timezone.utc).astimezone(tz).date() for t in r["timestamp"]]
    q = r["indicators"]["quote"][0]
    adj = (r["indicators"].get("adjclose") or [{}])[0].get("adjclose") or q["close"]
    df = pd.DataFrame({"close": q["close"], "adj": adj}, index=pd.Index(days, name="date"))
    df = df.dropna()
    return df[~df.index.duplicated(keep="last")].sort_index()


def daily(name: str, start: date, end: date | None = None) -> pd.DataFrame:
    end = end or date.today() + timedelta(days=1)
    p = lambda d: int(datetime(d.year, d.month, d.day, tzinfo=timezone.utc).timestamp())
    j = get(URL.format(sym=SYMBOLS.get(name, name)), params={
        "period1": p(start), "period2": p(end), "interval": "1d",
        "events": "div|split", "includeAdjustedClose": "true"}, retries=4).json()
    return parse_chart(j)
