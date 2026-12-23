from datetime import date

import pytest

from twalert.data import run, sources, store
from twalert.data.guard import Rule, check


def test_guard_pass_and_fail():
    rows = [{"代號": str(i), "比率": "50.1"} for i in range(10)]
    assert check(rows, Rule(5, ("代號",), {"比率": (0, 100)})) == []
    assert check(rows[:2], Rule(5))[0].startswith("筆數 2")
    bad = rows + [{"代號": "", "比率": "150"}]
    iss = check(bad, Rule(5, ("代號",), {"比率": (0, 100)}))
    assert any("缺 1 筆" in i for i in iss) and any("超出" in i for i in iss)
    assert any("相差" in i for i in check(rows, Rule(1), prev_rows=100))


def test_twse_json_formats():
    assert sources.twse_json({"stat": "OK", "fields": ["a", "b"], "data": [[1, 2]]}) == [{"a": 1, "b": 2}]
    assert sources.twse_json({"stat": "很抱歉，沒有符合條件的資料!"}) is None
    j = {"stat": "OK", "tables": [{"title": "大盤", "fields": ["x"], "data": [[0]]},
                                  {"title": "每日收盤行情(全部)", "fields": ["證券代號"], "data": [["2330"]]}]}
    assert sources.twse_json(j, "每日收盤行情") == [{"證券代號": "2330"}]
    with pytest.raises(ValueError):
        sources.twse_json({"stat": "ERROR"})


def test_taifex_and_bot_csv():
    t = "日期,商品名稱,身份別,多空未平倉口數淨額\n2026/12/07,臺股期貨,外資,-12345\n"
    assert sources.parse_taifex_csv(t)[0]["身份別"] == "外資"
    assert sources.parse_taifex_csv("<html>error</html>") is None
    fx = "日期,美元／新台幣,人民幣／新台幣\n2026/12/04,31.1,4.3\n2026/12/07,31.2,4.4\n"
    assert sources.parse_taifex_fx(fx, date(2026, 12, 7)) == [{"日期": "2026/12/07", "美元／新台幣": "31.2", "人民幣／新台幣": "4.4"}]
    assert sources.parse_taifex_fx(fx, date(2026, 12, 8)) is None


def test_fomc_parse():
    html = ('<h4>2027 FOMC Meetings</h4><div class="fomc-meeting__month col"><strong>January</strong></div>'
            '<div class="fomc-meeting__date col">26-27</div>'
            '<div class="fomc-meeting__month col"><strong>Apr/May</strong></div>'
            '<div class="fomc-meeting__date col">30-1</div>')
    assert sources.parse_fomc(html) == [{"事件": "FOMC", "日期": "2027-01-27"},
                                        {"事件": "FOMC", "日期": "2027-05-01"}]


def test_streak_and_prev():
    h = [{"date": "20261201", "sources": {"a": {"ok": False}}},
         {"date": "20261202", "sources": {"a": {"ok": True, "rows": 10}}},
         {"date": "20261205", "holiday": True, "sources": {}},
         {"date": "20261203", "sources": {"a": {"ok": True, "rows": 12}}}]
    assert store.streak(sorted(h, key=lambda x: x["date"]), "a") == 2
    assert store.prev_rows(h, "a", "20261203") == 10


@pytest.fixture
def fake(monkeypatch, tmp_path):
    for k in ("FIREBASE_SERVICE_ACCOUNT", "TELEGRAM_BOT_TOKEN", "GITHUB_STEP_SUMMARY"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    sent = []
    monkeypatch.setattr(run, "telegram", lambda t: sent.append(t))
    monkeypatch.setattr(run, "RETRY_WAIT", 0)
    good = [{"證券代號": str(i), "公司代號": str(i), "身份別": "外資", "幣別": "USD",
             "全體外資及陸資持股比率": "10", "日期": "2026-12-04", "漲跌幅": "0.5"} for i in range(1000)]
    srcs = [sources.Source(s.name, s.label, lambda d, g=good: g, s.rule, s.critical, s.history)
            for s in sources.SOURCES]
    monkeypatch.setattr(run, "SOURCES", srcs)
    monkeypatch.setattr(run, "BY_NAME", {s.name: s for s in srcs})
    monkeypatch.setattr(sources, "BY_NAME", {s.name: s for s in srcs})
    return srcs, sent, tmp_path


def test_daily_ok_archives(fake):
    srcs, sent, tmp = fake
    assert run.daily(date(2026, 12, 7)) == 0
    assert not sent
    assert (tmp / "raw/twse_insti/2026/20261207.csv.gz").exists()
    assert store.load_health()[-1]["data_ok"] is True


def test_daily_anomaly_alerts(fake):
    srcs, sent, _ = fake
    run.BY_NAME["twse_insti"].fetch = lambda d: [{"證券代號": "1"}]
    def boom(d):
        raise RuntimeError("HTTP 403")
    run.BY_NAME["fx"].fetch = boom
    assert run.daily(date(2026, 12, 7)) == 1
    assert "今日不發建議" in sent[0] and "HTTP 403" in sent[0]
    assert store.load_health()[-1]["data_ok"] is False


def test_daily_holiday(fake):
    srcs, sent, _ = fake
    run.BY_NAME["twse_price"].fetch = lambda d: None
    assert run.daily(date(2026, 12, 12)) == 0
    assert not sent and store.load_health()[-1]["holiday"] is True


def test_firestore_prefix(monkeypatch):
    assert store.col("health") == "twsa_health"
    monkeypatch.delenv("FS_RAW", raising=False)
    monkeypatch.setattr(store, "firestore", lambda: object())
    assert store.put_rows("20261207", "x", [{"a": 1}]) == 0


def test_daily_ping(fake):
    srcs, sent, _ = fake
    assert run.daily(date(2026, 12, 7), ping=True) == 0
    assert sent and "全部正常" in sent[0]


def test_fetch_lagged():
    calls = []
    def f(d):
        calls.append(d)
        if d == date(2026, 12, 8):
            raise ValueError("stat=查詢日期大於可查詢最大日期")
        return [{"a": 1}]
    s = sources.Source("x", "x", f, sources.Rule(1), lag=True)
    assert run.fetch_lagged(s, date(2026, 12, 8)) == [{"a": 1, "資料日期": "20261207"}]
    calls.clear()
    assert run.fetch_lagged(s, date(2026, 12, 7)) == [{"a": 1, "資料日期": "20261207"}]


def test_valuation_lagged():
    """本益比晚間才公布：16:30 取前一交易日，不報異常。"""
    assert sources.BY_NAME["twse_valuation"].lag and sources.BY_NAME["tpex_valuation"].lag


def test_daily_retry_failed_source(fake, monkeypatch):
    """連線失敗的來源補抓一次；補抓成功就不發異常通知。"""
    srcs, sent, _ = fake
    waits, n = [], {"n": 0}
    monkeypatch.setattr(run.time, "sleep", waits.append)
    s = srcs[-1]
    orig = s.fetch

    def flaky(d):
        n["n"] += 1
        if n["n"] == 1:
            raise RuntimeError("Read timed out")
        return orig(d)
    monkeypatch.setattr(s, "fetch", flaky)
    assert run.daily(date(2026, 12, 7)) == 0
    assert n["n"] == 2 and waits == [run.RETRY_WAIT] and not sent
