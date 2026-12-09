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


from twalert.factor import panel as P  # noqa: E402


def test_avail_dates_no_lookahead():
    a = P.rev_avail(pd.Series([202312, 202401]))
    assert list(a.dt.strftime("%Y-%m-%d")) == ["2024-01-11", "2024-02-11"]
    f = P.fin_avail(pd.Series([2023, 2023, 2023, 2023]), pd.Series([1, 2, 3, 4]))
    assert list(f.dt.strftime("%Y-%m-%d")) == ["2023-06-01", "2023-09-01", "2023-12-01", "2024-04-01"]


def test_roe_ttm():
    fin = pd.DataFrame({"code": ["1101"] * 5, "year": [2022] * 4 + [2023], "season": [1, 2, 3, 4, 1],
                        "ni_ytd": [10, 20, 30, 40, 15], "equity": [100] * 5})
    r = P.roe_ttm(fin)
    assert len(r) == 2 and r.iloc[0]["roe"] == 40 and r.iloc[1]["roe"] == 45


def test_panel_survivorship_and_returns():
    d = pd.bdate_range("2020-01-01", periods=6)
    rows = [(x, "1101", 10 + i, 0.0 if i == 0 else 1 / (9 + i), 1e8, 0, 0, 1) for i, x in enumerate(d)]
    rows += [(x, "2002", 20.0, 0.0, 1e8, 0, 0, 1) for x in d[:3]]  # 第 3 天後下市
    df = pd.DataFrame(rows, columns="date code close ret value fnet tnet fhold".split())
    p = P.build(df)
    assert p.last["2002"] == 2 and p.adj["2002"].iloc[-1] == 1.0  # 下市後持平，不被剔除
    assert abs(p.adj["1101"].iloc[-1] - 1.5) < 1e-9


def test_exright_total_return():
    ex = F.parse_exright([{"資料日期": "105年01月06日", "股票代號": "1101", "除權息參考價": "9.00"},
                          {"除權息日期": "105/01/07", "代號": "4157", "除權息參考價": "31.49"}])
    assert ex["date"].dt.strftime("%Y-%m-%d").tolist() == ["2016-01-06", "2016-01-07"]
    d = pd.bdate_range("2016-01-05", periods=2)
    df = pd.DataFrame([(d[0], "1101", 10.0, 0.0, 1e8, 0, 0, 1), (d[1], "1101", 9.0, -0.1, 1e8, 0, 0, 1)],
                      columns="date code close ret value fnet tnet fhold".split())
    p = P.build(df, exright=ex)
    assert abs(p.adj["1101"].iloc[-1] - 1.0) < 1e-9  # 除息 1 元：價格跌但總報酬 0


def test_insti_new_field_names():
    rows = [{"證券代號": "2330", "外陸資買進股數(不含外資自營商)": "9", "外陸資買賣超股數(不含外資自營商)": "1,000",
             "外資自營商買賣超股數": "7", "投信買賣超股數": "5"}]
    df = F.parse_insti(rows, "證券代號")
    assert df.loc[0, "fnet"] == 1000 and df.loc[0, "tnet"] == 5
    rows = [{"代號": "1", "外資及陸資(不含外資自營商)-買賣超股數": "-3", "外資自營商-買賣超股數": "8", "投信-買賣超股數": "2"}]
    assert F.parse_insti(rows, "代號").loc[0, "fnet"] == -3
