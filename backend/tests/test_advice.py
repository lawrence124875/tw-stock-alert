import json

import numpy as np
import pandas as pd

from fake_data import make
from twalert.advice import ind, long_plan as L, short as S, valuation as V
from twalert.data import store

SHORT = {"entry_gap": 0.02, "ma_days": 5, "entry_wait": 3, "atr_days": 14, "stop_atr": 1.5, "low_days": 10,
         "stop_mode": "tighter", "tp_atr": 3.0, "tp_mode": "min", "hold_days": 10, "exit_foreign_sell_days": 3,
         "exit_score": 10, "min_code_trades": 2, "bt_years": 1, "grid": {"stop_atr": [1.0, 1.5], "tp_atr": [2.0, 3.0]}}
LS = {"metric": "either", "years": 5, "min_hist_years": 1, "entry_pct": 50, "n_batches": 3, "batch_gap_months": 1,
      "dips": [0.1, 0.2], "dip_mult": 1.0, "high_days": 245, "reduce_pct": 90, "reduce_frac": 0.33,
      "rev_decline_months": 3, "hold_check_days": 245}
LE = {"dips": [0.1, 0.2], "dip_mult": 1.0, "high_days": 245, "ma_days": 200, "ma_buffer": 0.0, "ma_sell_frac": 1.0,
      "hold_check_days": 245}


def test_ind():
    assert ind.trade_stats([10, -5, 5, -5]) == {"n": 4, "win_rate": 50.0, "avg_ret": 1.25, "rr": 1.5, "avg_win": 7.5, "avg_loss": -5.0}
    r = ind.xirr([(pd.Timestamp("2020-01-01"), -100), (pd.Timestamp("2021-01-01"), 110)])
    assert abs(r - 10) < 0.1
    assert ind.pct_rank(pd.Series([1, 2, 3, 4]), 2.5) == 50.0
    assert ind.max_dd(pd.Series([1, 2, 1, 3])) == -50.0


def test_levels():
    q = dict(SHORT)
    stop, tgt = S.levels(100, 2, 95, 4.0, q)
    assert stop == 97 and tgt == 104  # tighter：ATR 停損 97 高於低點 95；min：歷史漲幅 4% 低於 ATR 106
    q.update(stop_mode="wider", tp_mode="atr")
    assert S.levels(100, 2, 95, 4.0, q) == (95, 106)


def test_short_backtest_and_today(tmp_path, monkeypatch):
    make(tmp_path, days=90, monkeypatch=monkeypatch)
    from twalert.signals import panel as P
    from twalert import history as H
    p = P.build(P.trading_days(H.dates("twse_price")[-1], 90))
    r = S.backtest(p, H.params("scoring"), SHORT, 20)
    assert r["signals"] > 0 and len(r["grid"]) == 4
    assert r["base"]["all"]["n"] > 0
    items = [{"code": "2330", "name": "x", "score": 75.0, "close": float(p["close"].iloc[-1]["2330"])}]
    out = S.today(items, p, SHORT, r)
    x = out[0]
    assert x["stop"] < x["close"] < x["target"] and x["entry_lo"] <= x["close"] < x["entry_hi"]
    assert set(x["raw"]["atr"]) == {"14"} and x["stats"]["n"] >= 0


def test_sim_etf_and_stock():
    idx = pd.bdate_range("2014-01-01", "2024-12-31")
    t = np.arange(len(idx))
    px = pd.Series(100 * (1 + 0.0003) ** t * (1 + 0.25 * np.sin(t / 200)), index=idx)
    res = {v: L.sim_etf(px, LE, v) for v in ("dca", "dip", "ma")}
    assert all(r["xirr"] is not None and r["mdd"] <= 0 for r in res.values())
    assert res["ma"]["ma_sells"] > 0 and res["dip"]["lots"] > res["dca"]["lots"]
    me = sorted(L.month_ends(idx))
    pe = pd.Series(15 * (1 + 0.25 * np.sin(np.arange(len(me)) / 6)), index=me)
    r = L.sim_stock(px, pe, pd.Series(dtype=float), pd.Series(dtype=float), pd.Series(dtype=float), LS)
    assert r["lots"] > 0 and r["reduces"] > 0 and r["xirr"] is not None
    st = L.val_state(me[-1], pe, pd.Series(dtype=float), pd.Series([10, 9, 8.0], index=me[-3:]), pd.Series(dtype=float), LS)
    assert st["roe_down"] and st["bad"]
    plan = L.stock_plan("2330", "x", 100.0, px, st, pe, pd.Series(dtype=float), LS, r)
    assert plan["action"] == "減碼" and plan["reduce_above"] and len(plan["dip_prices"]) == 2
    e = L.etf_plan("0050", "x", 100.0, px, LE, res)
    assert e["ma"] and e["high"] >= 100 * 0.5


def test_valuation_monthly(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    store.archive("twse_valuation", "20240131", [{"證券代號": "2330", "本益比": "20", "殖利率(%)": "2", "股價淨值比": "5"}])
    store.archive("twse_valuation", "20240115", [{"證券代號": "2330", "本益比": "99", "殖利率(%)": "2", "股價淨值比": "5"}])
    store.archive("tpex_valuation", "20240131", [{"股票代號": "6488", "本益比": "-", "殖利率(%)": "3", "股價淨值比": "2"}])
    v = V.monthly()
    assert v["pe"].loc[pd.Timestamp("2024-01-31"), "2330"] == 20
    assert "6488" not in v["pe"] and v["yield"].loc[pd.Timestamp("2024-01-31"), "6488"] == 3
    roe, src = V.roe_quarterly(v)
    assert "推估" in src


def test_clean_numpy():
    from twalert.advice.run import clean
    out = clean({"a": np.bool_(False), "b": [np.float64(1.5), np.int64(2)], "c": None})
    assert out == {"a": False, "b": [1.5, 2], "c": None} and type(out["a"]) is bool
