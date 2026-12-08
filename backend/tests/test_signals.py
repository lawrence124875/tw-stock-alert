import pytest

from fake_data import make
from twalert import history as H
from twalert.signals import panel as P, run as R, score as S
from twalert.paper import engine as E
from twalert.backtest import signals_bt as BT


@pytest.fixture
def data(tmp_path, monkeypatch):
    monkeypatch.delenv("FIREBASE_SERVICE_ACCOUNT", raising=False)
    return make(tmp_path, monkeypatch=monkeypatch)


def test_score_range_and_order(data):
    p = P.build(data[-25:])
    r = S.rank(p, H.params("scoring"))
    st = r["stock"]
    assert st.index[0] == "2330"                      # 外資連買者排第一
    assert st["score"].between(0, 100).all()
    assert "00632R" not in r["etf"].index            # 反向 ETF 排除
    assert r["etf"].index[0] == "0050"               # 受益權單位增加
    assert S.features(p)["f_streak"]["2330"] == 20


def test_build_lists_applies_sp500(data):
    out = R.build_lists(data[-1], H.params("scoring"))
    top = out["stocks"][0]
    assert top["sp500_ref"] and top["score"] == round(top["raw_score"] * 0.85, 1)
    assert any("標普 500 參考" in n for n in top["notes"])
    assert out["sectors"][0]["industry"] == "半導體業"
    assert R.summary_lines(out)


def test_paper_buy_then_sell_with_costs():
    cfg = {"capital": 100000, "entry_min_score": 50, "max_positions": 2, "max_weight": 0.5,
           "stop_loss": 0.05, "take_profit": 0.1, "exit_foreign_sell_days": 3, "max_hold_days": 30}
    b = E.Book(cash=100000)
    E.step(b, "d1", {"2330": 100.0}, {}, [{"code": "2330", "score": 80, "close": 100.0}], cfg, 50.0)
    assert b.positions[0]["qty"] == 500 and b.cash < 50000
    ev = E.step(b, "d2", {"2330": 111.0}, {}, [], cfg, 51.0)
    assert ev[0]["reason"] == "停利"
    t = b.trades[0]
    assert t["pnl"] == round(500 * 111 * (1 - 0.001425 - 0.003) - t["cost"], 0)
    s = E.stats(b, 100000)
    assert s["trades"] == 1 and s["win_rate"] == 100.0 and s["bench_return"] == 2.0


def test_paper_daily_and_backtest(data):
    out = R.build_lists(data[-1], H.params("scoring"))
    R.publish(out)
    o = E.daily(data[-1], out)
    assert o["positions"] and o["stats"]["trades"] == 0
    r = BT.run(data[-1], years=(3,))
    assert r["periods"]["3y"]["portfolio"]["trades"] >= 1
    assert r["advice"] and r["advice"][0]["stop"] < r["advice"][0]["entry"]
    assert "前段" in BT.to_md(r)


def test_maintenance_runs(data, tmp_path):
    import json
    (tmp_path / "params" / "maintenance.json").write_text(json.dumps(
        {"window": 20, "min_signals": 1, "gap_pp": 0, "grid": {"threshold": [40, 50], "stop_loss": [0.05], "take_profit": [0.1]}}))
    from twalert.strategy import maintain as M
    rep = M.run(data[-1])
    assert "suggestion" in rep and rep["recent_5d"]["n"] > 0
    assert M.main(["--end", data[-1]]) == 0


def test_premarket_refilter_and_intraday_confirm(data):
    from twalert.notify.premarket import refilter
    from twalert.intraday import monitor as MO, quotes as Q
    lst = {"stocks": [{"code": "2330", "score": 80.0, "notes": []}], "etfs": []}
    out = refilter(lst, -2.0)
    assert out["stocks"][0]["score"] == 68.0 and out["stocks"][0]["sp500_ref"]
    assert refilter(out, 0.5)["stocks"][0]["score"] == 80.0  # 重算時先還原原始分數
    q = Q.parse_mis({"msgArray": [{"c": "2330", "n": "台積電", "z": "-", "b": "1010_1005_", "y": "1000", "v": "30000", "d": "20261208"}]})
    assert q["2330"]["price"] == 1010
    cfg = {"price_chg_min": 0.5, "vol_pace_min": 1.0, "fut_chg_min": 0, "adr_premium_min": 0, "us_chg_min": 0}
    item = {"close": 1000, "features": {"value20": 200}}
    snap = {"fut": {"chg_pct": 0.3}, "adr_premium_pct": 5, "us": {"TSM": {"chg_pct": 1}}}
    c = MO.confirmations(item, q["2330"], snap, 0.5, cfg)
    assert len(c) == 5
    assert Q.parse_taifex({"RtData": {"QuoteList": [{"CID": "TXF", "SymbolID": "TXFL6-F", "CLastPrice": "23000", "CRefPrice": "22900"}]}})["price"] == 23000
