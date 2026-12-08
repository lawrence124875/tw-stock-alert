from datetime import date, timedelta

import pandas as pd
import pytest

from twalert import yahoo
from twalert.backtest import allocation, trend
from twalert.backtest.metrics import summarize
from twalert.signals import sp500_filter as f

D = [date(2020, 1, 1) + timedelta(days=i) for i in range(400)]


def test_sp500_filter():
    tiers = [[-1.5, 0.85], [-3, 0.7]]
    assert f.factor(-0.5, tiers) == 1.0 and f.factor(-2, tiers) == 0.85 and f.factor(-4, tiers) == 0.7
    sig = [{"score": 80, "side": "buy"}, {"score": 60, "side": "sell"}]
    f.apply(sig, -3.2, tiers)
    assert sig[0]["score"] == 56.0 and sig[0]["sp500_ref"] and f.NOTE in sig[0]["notes"][0]
    assert "sp500_ref" not in sig[1]
    assert f.apply([{"score": 80}], -3.2, [])[0]["score"] == 80  # 無參數不打折


def test_parse_mix_and_metrics():
    assert allocation.parse_mix("00631L:50") == {"00631L": 0.5, "CASH": 0.5}
    with pytest.raises(ValueError):
        allocation.parse_mix("0050:80,00631L:30")
    s = summarize(pd.Series([100, 120, 60, 90], index=D[:4]))
    assert s["max_drawdown"] == -50.0 and s["total_return"] == -10.0


def test_allocation_rebalance_counts():
    a = pd.Series([100 * 1.001 ** i for i in range(400)], index=D)
    b = pd.Series([100 * (1.003 if i % 2 else 0.999) ** i for i in range(400)], index=D)
    px = pd.DataFrame({"0050": a, "00631L": b})
    w = {"0050": .5, "00631L": .5}
    none = allocation.run(px, w, "none")
    yearly = allocation.run(px, w, "yearly")
    assert none["rebalances"] == 0 and yearly["rebalances"] == 1  # 2020→2021 一次
    assert allocation.run(px, {"0050": 1.0}, "monthly")["total_return"] == pytest.approx(
        (1.001 ** 399 - 1) * 100 - 0.14, abs=0.1)
    assert allocation.run(px, {"0050": 1.0}, "yearly")["rebalances"] == 0  # 單一資產無偏離不算
    cash = allocation.run(px, {"0050": .5, "CASH": .5}, "band:5")
    assert 0 < cash["total_return"] < none["total_return"] + 100


def test_trend_no_lookahead():
    idx = pd.Series([100 + i for i in range(200)] + [300 - 0.5 * i for i in range(200)], index=D)
    etf = idx.copy()
    r = trend.run(idx, etf, 20)
    t, bh = r["trend"], r["buy_hold"]
    assert t["entries"] == 1 and t["exits"] == 1
    assert t["max_drawdown"] > bh["max_drawdown"]  # 跌勢中轉現金，跌幅較小
    assert t["trades"][0]["action"] == "買進"


def test_yahoo_parse():
    j = {"chart": {"result": [{"meta": {"exchangeTimezoneName": "Asia/Taipei"},
         "timestamp": [1764896400, 1764982800],
         "indicators": {"quote": [{"close": [50.0, None]}], "adjclose": [{"adjclose": [49.0, None]}]}}]}}
    df = yahoo.parse_chart(j)
    assert len(df) == 1 and df["adj"].iloc[0] == 49.0


def test_sp500_effect():
    from twalert.backtest import sp500_effect as e
    tw = D[1:30]
    sp = pd.Series([100.0] * 30, index=D[:30])
    sp.iloc[10] = 95  # D[10] 大跌 5%，對應台股 D[11]
    chg = e.tag(tw, sp)
    assert chg[D[11]] == pytest.approx(-5) and chg[D[10]] == 0
    etf = pd.Series(range(100, 129), index=tw, dtype=float)
    res = e.run(etf, chg, [[-1.5, 0.85]], hold=5)
    assert res[0]["n"] == 23 and res[1]["n"] == 1 and res[1]["win_rate"] == 100.0
