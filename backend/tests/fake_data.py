"""測試用假資料：在 tmp 建立私人 repo 結構（raw/、params/）。參數為測試值，非策略。"""
from __future__ import annotations
import json
from datetime import date, timedelta

import numpy as np

from twalert.data import store


def make(root, days=60, seed=1, monkeypatch=None):
    import os
    if monkeypatch:
        monkeypatch.setenv("DATA_DIR", str(root))
    else:
        os.environ["DATA_DIR"] = str(root)
    rng = np.random.default_rng(seed)
    codes = ["2330", "2317", "2454", "0050", "00878", "00632R"]
    px = {c: 100.0 for c in codes}
    units = {c: 1e9 for c in codes}
    d = date(2026, 1, 1)
    ymds = []
    while len(ymds) < days:
        d += timedelta(days=1)
        if d.weekday() >= 5:
            continue
        ymd = d.strftime("%Y%m%d")
        ymds.append(ymd)
        price, insti, fh = [], [], []
        for i, c in enumerate(codes):
            drift = 0.004 if c in ("2330", "0050") else -0.001
            px[c] *= 1 + drift + rng.normal(0, 0.01)
            units[c] *= 1.002 if c == "0050" else 1.0
            vol = 5_000_000
            fnet = (1 if c in ("2330", "0050") else -1) * vol * 0.1
            price.append({"證券代號": c, "證券名稱": f"名{c}", "成交股數": f"{vol:,}", "開盤價": f"{px[c]:.2f}",
                          "最高價": f"{px[c] * 1.01:.2f}", "最低價": f"{px[c] * 0.99:.2f}", "收盤價": f"{px[c]:.2f}"})
            insti.append({"證券代號": c, "證券名稱": f"名{c}", "外陸資買賣超股數(不含外資自營商)": f"{fnet:,.0f}",
                          "投信買賣超股數": f"{fnet / 3:,.0f}"})
            fh.append({"證券代號": c, "發行股數": f"{units[c]:,.0f}", "全體外資及陸資持股比率": "50.0"})
        store.archive("twse_price", ymd, price)
        store.archive("twse_insti", ymd, insti)
        store.archive("twse_foreign_hold", ymd, fh)
        store.archive("fx", ymd, [{"日期": ymd, "美元／新台幣": f"{32 - len(ymds) * 0.01:.3f}"}])
        store.archive("taifex_fut_insti", ymd, [{"身份別": "外資", "多空未平倉口數淨額": str(-30000 + len(ymds) * 100)}])
        store.archive("sp500", ymd, [{"日期": ymd, "收盤": "6000", "漲跌幅": "-2.0"}])
    store.archive("twse_revenue", ymds[-1], [{"公司代號": "2330", "產業別": "半導體業", "營業收入-去年同月增減(%)": "30",
                                              "累計營業收入-前期比較增減(%)": "25"},
                                             {"公司代號": "2317", "產業別": "其他電子業", "營業收入-去年同月增減(%)": "-5"}])
    feat = {"f_streak": [20, 0, 5], "f_int5": [20, 0, 10], "rev_yoy": [10, 0, 30], "mom20": [10, -2, 8],
            "mkt_fx": [5, -1, 1], "unit_chg5": [20, 0, 2]}
    p = root / "params"
    p.mkdir(exist_ok=True)
    (p / "scoring.json").write_text(json.dumps({"push_threshold": 50, "n": {"stock": 2, "etf": 2},
                                                "stock": {"features": feat, "filters": {}},
                                                "etf": {"features": feat, "filters": {}}}))
    (p / "paper.json").write_text(json.dumps({"capital": 1_000_000, "entry_min_score": 50, "max_positions": 3,
                                              "max_weight": 0.3, "stop_loss": 0.05, "take_profit": 0.08,
                                              "exit_foreign_sell_days": 3, "max_hold_days": 10}))
    (p / "sp500_filter.json").write_text(json.dumps({"tiers": [[-3, 0.7], [-1.5, 0.85]]}))
    return ymds
