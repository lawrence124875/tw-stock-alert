from datetime import date

import numpy as np
import pandas as pd

from twalert.data import http
from twalert.factor import fetch as F


class R:
    def __init__(self, j=None, text=""):
        self._j, self.text = j, text

    def json(self):
        return self._j


def fake_get(url, params=None, data=None, **kw):
    if "MI_INDEX" in url:
        return R({"stat": "OK", "tables": [{"title": "x 每日收盤行情(全部)", "fields": ["證券代號", "收盤價", "漲跌(+/-)", "漲跌價差", "成交金額"],
                                         "data": [["2330", "110", "<p>+</p>", "10", "1,000"], ["0050", "50", "<p>-</p>", "1", "9"],
                                                  ["2330A", "1", "", "0", "1"]]}]})
    if "dailyQuotes" in url:
        return R({"tables": [{"fields": ["代號", "收盤", "漲跌", "成交金額(元)"], "data": [["1256", "133", "-0.50", "100"]]},
                             {"fields": ["代號", "收盤", "漲跌", "成交金額(元)"], "data": [["5364", " ---", "---", "0"]]}]})
    if "T86" in url:
        return R({"stat": "OK", "fields": ["證券代號", "外資買賣超股數", "投信買賣超股數"], "data": [["2330", "1,000", "-5"]]})
    if "dailyTrade" in url:
        return R({"tables": [{}, {"fields": ["代號", "外資及陸資淨買股數", "投信淨買股數"], "data": [["1256", "-3,000", "7"]]}]})
    if "MI_QFIIS" in url:
        return R({"stat": "OK", "fields": ["證券代號", "外資及陸資尚可投資比率", "全體外資及陸資持股比率"], "data": [["2330", "20", "75.5"]]})
    if "qfii" in url:
        return R({"tables": [{"fields": ["代號", "僑外資及陸資持股比率(E=C/A)"], "data": [["1256", "8.5%"]]}]})
    raise AssertionError(url)


def test_fetch_day(monkeypatch):
    monkeypatch.setattr(http, "get", fake_get)
    monkeypatch.setattr("twalert.data.sources.get", fake_get)
    df, miss = F.fetch_day(date(2016, 1, 4))
    assert miss == []
    df = df[df["code"].map(F.keep_code)].set_index("code")
    assert set(df.index) == {"2330", "0050", "1256", "5364"}
    assert abs(df.loc["2330", "ret"] - 0.1) < 1e-9 and df.loc["2330", "fnet"] == 1000 and df.loc["2330", "fhold"] == 75.5
    assert df.loc["1256", "tnet"] == 7 and df.loc["1256", "fhold"] == 8.5 and np.isnan(df.loc["5364", "close"])
