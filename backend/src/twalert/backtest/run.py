"""回測 CLI。設定優先序：命令列 > 私人 repo params/backtest.json。
結果只寫入私人 repo backtest/（公開 repo 日誌不印任何績效數字）。"""
from __future__ import annotations
import argparse
import json
import os
import sys
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

from .. import yahoo
from . import allocation, sp500_effect, trend

MAX_DAY_MOVE = 0.35  # 還原價單日變動超過此值 → 疑似分割未還原，停止


def load_prices(names: list[str], start: date) -> pd.DataFrame:
    cols = {}
    for n in names:
        df = yahoo.daily(n, start)
        if df.empty:
            raise RuntimeError(f"{n} 抓不到資料")
        cols[n] = df["adj"]
    px = pd.DataFrame(cols).dropna()
    jump = px.pct_change().abs().max()
    bad = [n for n in names if n != "TAIEX" and jump[n] > MAX_DAY_MOVE]
    if bad:
        raise RuntimeError(f"疑似分割/權值未還原：{bad}")
    return px


def pct(x):
    return f"{x:+.2f}%"


def alloc_report(px, cfg) -> tuple[list[dict], list[str]]:
    rows, md = [], ["## 資產配置回測", "",
                    "| 組合 | 再平衡 | 總報酬 | 年化 | 最大跌幅 | 再平衡次數 | 交易成本 |", "|---|---|---|---|---|---|---|"]
    for name, mix in cfg["mixes"].items():
        w = allocation.parse_mix(mix) if isinstance(mix, str) else mix
        for rule in cfg["rebalance"]:
            r = allocation.run(px, w, rule, cfg.get("cash_rate", 0.0))
            rows.append({"mix": name, "weights": w, "rule": rule, **r})
            md.append(f"| {name} | {rule} | {pct(r['total_return'])} | {pct(r['cagr'])} | "
                      f"{r['max_drawdown']:.2f}% | {r['rebalances']} | {r['cost_pct']:.2f}% |")
    return rows, md


def trend_report(idx, etf, cfg, start) -> tuple[list[dict], list[str]]:
    rows, md = [], ["## 指數趨勢法回測（加權指數 vs 均線 → 0050／現金）", "",
                    "| 策略 | 總報酬 | 年化 | 最大跌幅 | 進場 | 出場 | 持有時間 |", "|---|---|---|---|---|---|---|"]
    bh = None
    for n in cfg["ma"]:
        r = trend.run(idx, etf, int(n), start, cfg.get("cash_rate", 0.0))
        t, bh = r["trend"], r["buy_hold"]
        rows.append(r)
        md.append(f"| {n} 日均線 | {pct(t['total_return'])} | {pct(t['cagr'])} | {t['max_drawdown']:.2f}% | "
                  f"{t['entries']} | {t['exits']} | {t['in_market_pct']}% |")
    md.append(f"| 0050 買進持有 | {pct(bh['total_return'])} | {pct(bh['cagr'])} | {bh['max_drawdown']:.2f}% | 1 | 0 | 100% |")
    return rows, md


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--years", type=int)
    ap.add_argument("--mixes", help="以 ; 分隔組合，例：0050:100;00631L:50;0050:50,00631L:50")
    ap.add_argument("--rebalance", help="以 ; 分隔規則，例：none;yearly;band:10")
    ap.add_argument("--ma", help="均線天數，逗號分隔，例：200 或 60,120,200")
    ap.add_argument("--only", choices=["alloc", "trend", "sp500"])
    ap.add_argument("--selfcheck", action="store_true", help="只檢查資料完整性，不算績效")
    a = ap.parse_args(argv)

    root = Path(os.getenv("DATA_DIR", ""))
    pfile = root / "params" / "backtest.json"
    cfg = json.loads(pfile.read_text("utf-8")) if pfile.is_file() else {}
    years = a.years or cfg.get("years", 10)
    al = cfg.get("alloc", {}) | ({"mixes": {m: m for m in a.mixes.split(";") if m}} if a.mixes else {})
    if a.rebalance:
        al["rebalance"] = [r for r in a.rebalance.split(";") if r]
    tr = cfg.get("trend", {}) | ({"ma": [int(x) for x in a.ma.split(",")]} if a.ma else {})

    end = date.today()
    start = end - timedelta(days=int(years * 365.25))
    max_ma = max(tr.get("ma") or [200])
    px = load_prices(["0050", "00631L", "TAIEX"], start - timedelta(days=int(max_ma * 1.6) + 30))
    if a.selfcheck:
        print(f"資料檢查 OK：{len(px)} 交易日，{px.index[0]} ~ {px.index[-1]}，欄位 {list(px.columns)}")
        return 0
    if not root.is_dir():
        print("::error::未設定 DATA_REPO_TOKEN，結果無處可存（公開 repo 不得輸出績效）")
        return 1
    if not al.get("mixes") and not tr.get("ma"):
        print("::error::沒有回測設定（params/backtest.json 或 workflow 輸入）")
        return 1

    win = px[px.index >= start]
    md = [f"# 回測報告 {end}", "", f"期間：{win.index[0]} ~ {win.index[-1]}（{years} 年，盤後還原收盤價，含手續費與 ETF 證交稅）", ""]
    out = {"generated": str(end), "years": years}
    if al.get("mixes") and a.only != "trend":
        al.setdefault("rebalance", ["none"])
        out["alloc"], m = alloc_report(win, al)
        md += m + [""]
    if tr.get("ma") and a.only != "alloc":
        out["trend"], m = trend_report(px["TAIEX"], px["0050"], tr, start)
        md += m + ["", "註：第 t 日收盤判斷、t+1 日收盤成交；進出場明細見同名 .json。"]
    sp_tiers = root / "params" / "sp500_filter.json"
    if sp_tiers.is_file() and a.only in (None, "sp500"):
        tiers = json.loads(sp_tiers.read_text("utf-8"))["tiers"]
        sp = yahoo.daily("SP500", start - timedelta(days=10))["close"]
        chg = sp500_effect.tag(win.index, sp)
        md += ["", "## 標普過濾檢驗（前晚標普跌幅 → 當日收盤買 0050）", "",
               "| 分組 | 持有 | 次數 | 勝率 | 平均報酬 | 平均期間最大跌幅 | 最差跌幅 |", "|---|---|---|---|---|---|---|"]
        out["sp500"] = {}
        for h in (5, 20):
            res = sp500_effect.run(win["0050"], chg, tiers, h)
            out["sp500"][h] = res
            md += [f"| {r['group']} | {h} 日 | {r['n']} | {r.get('win_rate', '-')}% | {r.get('avg_return', '-')}% | "
                   f"{r.get('avg_max_dd', '-')}% | {r.get('worst_dd', '-')}% |" for r in res]
    dest = root / "backtest"
    dest.mkdir(exist_ok=True)
    (dest / f"{end}-report.md").write_text("\n".join(md) + "\n", "utf-8")
    (dest / f"{end}-report.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), "utf-8")
    (dest / "latest.md").write_text("\n".join(md) + "\n", "utf-8")
    print(f"完成，已寫入私人 repo backtest/{end}-report.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
