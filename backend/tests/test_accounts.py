import json

import pytest

from fake_data import make
from twalert import costs as C, history as H
from twalert.accounts import book as K, gate as G, run as AR, track
from twalert.signals import run as R


@pytest.fixture
def data(tmp_path, monkeypatch):
    monkeypatch.delenv("FIREBASE_SERVICE_ACCOUNT", raising=False)
    ymds = make(tmp_path, monkeypatch=monkeypatch)
    p = tmp_path / "params"
    acc = {"capital": 300000, "max_weight": 0.3, "max_positions": 3, "entry_min_score": 40,
           "stop_loss": 0.05, "take_profit": 0.1, "exit_foreign_sell_days": 3, "max_hold_days": 10}
    (p / "accounts.json").write_text(json.dumps({"short": acc, "long": acc, "us_etf": acc}))
    (p / "costs.json").write_text(json.dumps({"fee_discount": 0.6, "fee_min": 20, "fee_min_odd": 1, "slippage": 0.001}))
    (p / "gate.json").write_text(json.dumps({
        "stages": {"sim": {"deploy": 1}, "small": {"deploy": 0.15, "max_trade_loss": 0.01}, "normal": {"deploy": 1}},
        "up_sim": {"min_months": 6, "min_trades": 50, "min_pf": 1.3, "max_mdd": 15, "mdd_vs_bt": 1.5, "win_gap_pp": 10,
                   "health_weeks": 4, "pullback": 5},
        "up_small": {"min_months": 3, "max_ret_gap_pp": 5, "max_win_gap_pp": 10},
        "down": {"max_mdd": 15, "red_weeks": 2}}))
    return ymds


def test_odd_lot_costs():
    c = C.Costs(fee_discount=0.6, fee_min=20, fee_min_odd=1, slippage=0.001)
    b = K.new_book(300000, "d0")
    cfg = {"max_weight": 0.1, "max_positions": 5}
    e = K.buy(b, "d1", {"code": "2330", "score": 80}, 1000.0, cfg, c, {"name": "sim"})
    assert e["qty"] == 29                      # 30000 ÷ 1001 → 29 股零股
    assert e["fee"] == round(max(29 * 1001 * 0.001425 * 0.6, 1), 2)
    s = K.sell(b, "d2", b["positions"][0], 1100.0, "停利", c)
    amt = 29 * 1100 * 0.999
    assert s["pnl"] == round(amt - max(amt * 0.001425 * 0.6, 1) - amt * 0.003 - e["cost"], 2)


def test_small_stage_limits():
    c = C.Costs()
    b = K.new_book(300000, "d0")
    st = {"name": "small", "deploy": 0.15, "max_trade_loss": 0.01}
    e = K.buy(b, "d1", {"code": "2330", "score": 80}, 100.0, {"max_weight": 0.5, "max_positions": 5, "stop_loss": 0.05}, c, st)
    assert e["cost"] <= 300000 * 0.01 / 0.05 + 1    # 單筆最大虧損 1%


def test_accounts_daily_and_capital_change(data, tmp_path):
    out = R.build_lists(data[-2], H.params("scoring"))
    o = AR.daily(data[-2], out)
    assert set(o["docs"]) == {"short", "long", "us_etf"}
    short = o["docs"]["short"]
    assert short["pending"] and not short["positions"]          # 盤後訊號 → 隔日開盤
    out2 = R.build_lists(data[-1], H.params("scoring"))
    o2 = AR.daily(data[-1], out2)
    pos = o2["docs"]["short"]["positions"]
    assert pos and pos[0]["src"] == "盤後"
    assert "sim→small" in o2["docs"]["short"]["checklist"]
    # 改本金 → 封存＋重算＋門檻重計時
    cfg = json.loads((tmp_path / "params" / "accounts.json").read_text())
    cfg["short"]["capital"] = 500000
    (tmp_path / "params" / "accounts.json").write_text(json.dumps(cfg))
    st = json.loads((tmp_path / "paper" / "accounts" / "short.json").read_text())
    st["sim"]["curve"] = st["sim"]["curve"][:-1]   # 讓今日重跑
    (tmp_path / "paper" / "accounts" / "short.json").write_text(json.dumps(st))
    o3 = AR.daily(data[-1], out2)
    assert o3["docs"]["short"]["summary"]["capital"] == 500000
    assert list((tmp_path / "paper" / "accounts" / "archive").glob("short-*.json"))
    assert any("本金" in m for m in o3["msgs"])


def test_track_returns(data):
    track.add([{"d": data[0], "code": "2330", "name": "x", "price": 100.0, "src": "盤後", "score": 80}])
    s = track.update(data[-1])
    assert s["d5"]["n"] == 1 and s["d20"]["avg"] is not None and s["d60"]["n"] == 0


def test_gate_upgrade_and_downgrade(data):
    g = H.params("gate")
    st = AR.fresh("short", 300000, "20250101")
    st["gate_start"] = "20250101"
    st["params_hash"] = G.params_hash()
    eq = 300000
    for i in range(200):
        eq *= 1.002 if i % 30 else 0.95
        st["sim"]["curve"].append({"d": f"2025{(i // 20) + 1:02d}{(i % 20) + 1:02d}", "equity": eq, "bh": 1 - (0.06 if i == 50 else 0)})
    st["sim"]["curve"][-1]["bh"] = 0.99
    st["sim"]["trades"] = [{"sell_date": "20250301", "pnl": 100 if k % 3 else -50, "ret_pct": 1} for k in range(60)]
    st["health"] = [{"date": f"2025100{k}", "red": False} for k in range(4)]
    H.write_json("backtest/signals.json", {"periods": {"10y": {"portfolio": {"win_rate": 60, "max_drawdown": -20}}}})
    L = G.check_up_sim(st, "20251231", g)
    assert len(L) == 10
    st["health"].append({"date": "20251201", "red": True})
    st["health"].append({"date": "20251208", "red": True})
    st["stage"], st["live"], st["stage_since"] = "small", K.new_book(300000, "20251101"), "20251101"
    ev = G.evaluate(st, "20251231", g)
    assert ev and ev["to"] == "sim" and "紅燈" in ev["reasons"][0]
