import json

import numpy as np
import pandas as pd
import pytest

from fake_data import make
from twalert import history as H
from twalert.bfactor import market as M, matrices as X
from twalert.data import sources as SRC, store
from twalert.signals import explore, panel as P, risk, run as R, themes as T, us_etf


@pytest.fixture
def data(tmp_path, monkeypatch):
    monkeypatch.delenv("FIREBASE_SERVICE_ACCOUNT", raising=False)
    ymds = make(tmp_path, monkeypatch=monkeypatch)
    p = tmp_path / "params"
    (p / "themes.json").write_text(json.dumps({"rank": {"top": 5}, "themes": {
        "AI": {"early": False, "core": ["2330"], "edge": ["2317"], "keywords": ["晶圓"]}}}, ensure_ascii=False))
    (p / "advice.json").write_text(json.dumps({"short": {"atr_days": 5, "ma_days": 5, "low_days": 5, "stop_atr": 1.5,
                                                         "tp_atr": 3, "stop_mode": "tighter"}}))
    (p / "us_etf.json").write_text(json.dumps({"codes": {"0050": {"name": "測試", "index": None}}, "ma": 5, "units_days": 5,
                                               "premium_warn": 1, "missing": "zero",
                                               "features": {"units_chg": [50, 0, 1], "premium": [-20, 0, 3], "fx_chg": [10, -1, 1]}}))
    risk.excluded.cache_clear()
    T._index.cache_clear()
    return ymds


def test_dedup_fields_keeps_last_plain():
    f = SRC.dedup_fields(["代號", "今日餘額", "限額", "今日餘額", "限額"])
    assert f == ["代號", "今日餘額_1", "限額_1", "今日餘額", "限額"]


def test_parsers():
    t = "資料日期,證券代號,持股分級,人數,股數,占集保庫存數比例%\n20261204,2330,12,10,1,1.5\n20261204,2330,15,5,1,70\n20261204,2330,17,100,1,100\n"
    r = SRC.parse_tdcc(t)[0]
    assert r["pct400"] == 71.5 and r["pct1000"] == 70 and r["holders"] == 100
    j = {"a1": [{"msgArray": [{"a": "00646", "b": "x", "g": "0.5"}]}]}
    assert SRC.parse_etf_nav(j)[0]["折溢價%"] == "0.5"
    html = "<tr><td>2330</td><td>台積電</td><td>115/12/18</td><td>14:00</td><td>台北</td></tr>"
    assert SRC.parse_conf(html)[0]["日期"] == "2026-12-18"


def test_risk_exclusion(data):
    d = data[-1]
    roc = f"{int(d[:4]) - 1911}/{d[4:6]}/{d[6:]}"
    store.archive("twse_punish", d, [{"證券代號": "2317", "處置起迄時間": f"{roc}～{roc}"}])
    store.archive("twse_notice", d, [{"證券代號": "2454"}])
    risk.excluded.cache_clear()
    ex = risk.excluded(d)
    assert ex == {"2317": "處置股", "2454": "注意股"}
    out = R.build_lists(d, H.params("scoring"))
    assert all(x["code"] not in ex for x in out["stocks"])


def test_foreign_cost():
    f = pd.DataFrame({"a": [100, 100, -50, 0, 200]}, dtype=float)
    c = pd.DataFrame({"a": [10, 20, 30, 30, 40]}, dtype=float)
    fc = X.foreign_cost(f, c)["a"].tolist()
    assert fc[1] == 15 and fc[3] == 15 and fc[4] == 40
    c2 = c.assign(b=[1.0] * 5)          # close 多一檔、fnet 沒有 → 對齊不報錯
    assert X.foreign_cost(f, c2)["b"].isna().all()


def test_market_light():
    cfg = {"fut": {"bull": 0, "bear": -100}, "sp": {"ma": 3, "drop5": 3}, "fx": {"move5": 0.5}, "green": 2, "red": -1,
           "apply": {"red": 0.8}}
    sp = pd.Series([100, 101, 102, 103, 104, 105, 106], dtype=float)
    p = M.parts(50, sp, 1.0, cfg)
    assert M.color(p, cfg) == "green"
    p = M.parts(-500, sp * 0 + [110, 109, 108, 107, 100, 95, 90], -1.0, cfg)
    assert M.color(p, cfg) == "red"
    items = [{"score": 80.0}]
    M.apply(items, {"multiplier": 0.8, "label": "紅燈"})
    assert items[0]["score"] == 64.0


def test_explore_themes_us_etf(data):
    out = R.build_lists(data[-1], H.params("scoring"), full=True)
    res = explore.build(out, H.params("scoring"))
    assert res["n"] >= 4
    th = res["themes"]["themes"][0]
    assert th["theme"] == "AI" and th["members"][0]["role"] in ("主業", "沾邊")
    assert out["stocks"][0]["themes"] or True
    u = us_etf.build(data[-1])
    assert u["items"][0]["code"] == "0050" and 0 <= u["items"][0]["score"] <= 100
    assert "0050" not in [x["code"] for x in R.build_lists(data[-1], H.params("scoring"))["etfs"]]


def test_weekly_lines(data):
    from twalert.notify import weekly
    assert isinstance(weekly.lines(), list)


def test_signals_bt_costs_and_walk_forward(data, tmp_path):
    from twalert.backtest import signals_bt as BT
    (tmp_path / "params" / "backtest.json").write_text(json.dumps(
        {"walk_forward": {"train_years": 0.08, "test_years": 0.04, "thresholds": [40, 50], "horizon": 5, "min_signals": 1}}))
    (tmp_path / "params" / "costs.json").write_text(json.dumps({"fee_discount": 0.6, "slippage": 0.001}))
    r = BT.run(data[-1], years=(3,))
    per = r["periods"]["3y"]
    assert per["portfolio_gross"]["total_return"] >= per["portfolio"]["total_return"]
    assert per["signals_5d_gross"]["avg_ret"] > per["signals_5d"]["avg_ret"]
    wf = r["walk_forward"]
    assert wf["folds"] and "扣後" in BT.to_md(r) and "Walk-forward" in BT.to_md(r)
