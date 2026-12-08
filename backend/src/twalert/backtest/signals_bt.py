"""模組4：個股／ETF 訊號回測（用私人 repo 歷史原始檔，與每日評分同一套公式）。
・每個交易日收盤評分 → 分數 ≥ 門檻的名單為訊號，算 5／20 日後報酬（扣手續費與證交稅）、勝率、平均報酬
・依模擬交易規則（params/paper.json）跑整段資金曲線，算總報酬、年化、最大回撤，並與 0050 買進持有比較
・前段（70%）找條件、後段（30%）驗證；3／5／10 年分段（受限於已回補的資料長度）
・依分數級距統計歷史勝率，對今日名單產生建議進場價、停損價、停利價
結果只寫私人 repo backtest/signals.* 與 Firestore twsa_backtest（App 報表）。
python -m twalert.backtest.signals_bt [--end YYYYMMDD]"""
from __future__ import annotations
import argparse
import sys

import numpy as np
import pandas as pd

from .. import history as H
from ..config import FEE_RATE, TAX_ETF, TAX_STOCK
from ..data import store
from ..paper.engine import BENCH, Book, foreign_sell_streak, stats, step
from ..signals import panel as P
from ..signals.score import rank

WARMUP = 20
BUCKETS = [(0, 60), (60, 70), (70, 80), (80, 90), (90, 101)]


def daily_scores(p: P.Panel, cfg: dict, top: int = 30, start: int = WARMUP) -> dict[int, list[dict]]:
    """每日排名（個股＋ETF 各取前 top 名），回測與參數搜尋共用。"""
    out = {}
    for i in range(start, len(p.dates)):
        r = rank(p, cfg, i)
        day = []
        for kind, df in r.items():
            for c, row in df.head(top).iterrows():
                day.append({"code": c, "kind": kind, "score": float(row["score"]), "close": float(row["close"]),
                            "name": p.names.get(c, "")})
        out[i] = day
    return out


def fwd_returns(p: P.Panel, sigs: dict[int, list[dict]], thr: float, horizons=(5, 20)) -> pd.DataFrame:
    close = p["close"]
    rows = []
    n = len(p.dates)
    for i, day in sigs.items():
        for s in day:
            if s["score"] < thr:
                continue
            r = {"i": i, "d": p.dates[i], "code": s["code"], "kind": s["kind"], "score": s["score"]}
            tax = TAX_ETF if s["kind"] == "etf" else TAX_STOCK
            for h in horizons:
                if i + h < n and pd.notna(px := close.iloc[i + h].get(s["code"])):
                    gross = px / s["close"]
                    r[f"r{h}"] = (gross * (1 - FEE_RATE - tax) / (1 + FEE_RATE) - 1) * 100
                    win = close[s["code"]].iloc[i: i + h + 1]
                    r[f"dd{h}"] = (win.min() / s["close"] - 1) * 100
            rows.append(r)
    return pd.DataFrame(rows)


def agg(df: pd.DataFrame, h: int) -> dict:
    col = f"r{h}"
    if df.empty or col not in df:
        return {"n": 0}
    x = df[col].dropna()
    if x.empty:
        return {"n": 0}
    return {"n": int(len(x)), "win_rate": round(float((x > 0).mean() * 100), 1),
            "avg_ret": round(float(x.mean()), 2), "median_ret": round(float(x.median()), 2),
            "avg_dd": round(float(df[f"dd{h}"].dropna().mean()), 2)}


def simulate(p: P.Panel, sigs: dict[int, list[dict]], pcfg: dict, i0: int, i1: int) -> Book:
    b = Book(cash=float(pcfg["capital"]))
    close, fnet = p["close"], p["fnet"]
    for i in range(i0, i1):
        px = close.iloc[i].dropna().to_dict()
        fs = {}
        if b.positions:
            from ..signals.score import _streak
            win = fnet.iloc[max(0, i - 19): i + 1][[x["code"] for x in b.positions if x["code"] in fnet]]
            fs = _streak(win.fillna(0) < 0).to_dict() if not win.empty else {}
        step(b, p.dates[i], px, fs, sigs.get(i, []), pcfg, px.get(BENCH))
    return b


def curve_metrics(b: Book, capital: float) -> dict:
    s = stats(b, capital)
    n = len(b.curve)
    yrs = max(n / 245, 1e-9)
    eq = b.curve[-1]["equity"] / capital if b.curve else 1
    bench = b.curve[-1]["bench"] if b.curve and b.curve[-1].get("bench") else None
    bc = pd.Series([c["bench"] for c in b.curve if c.get("bench")], dtype=float)
    return {**s, "cagr": round((eq ** (1 / yrs) - 1) * 100, 2),
            "bench_cagr": round((bench ** (1 / yrs) - 1) * 100, 2) if bench else None,
            "bench_mdd": round(float((bc / bc.cummax() - 1).min() * 100), 2) if len(bc) else None,
            "start": b.curve[0]["d"] if b.curve else None, "end": b.curve[-1]["d"] if b.curve else None}


def buckets(df: pd.DataFrame) -> list[dict]:
    out = []
    for lo, hi in BUCKETS:
        sub = df[(df.score >= lo) & (df.score < hi)] if not df.empty else df
        out.append({"range": f"{lo}–{min(hi, 100)}", "d5": agg(sub, 5), "d20": agg(sub, 20)})
    return out


def advice(items: list[dict], bk: list[dict], pcfg: dict) -> list[dict]:
    """建議進出場點：進場＝最新收盤附近，停損／停利依模擬交易規則，附同分數級距歷史勝率。"""
    out = []
    for x in items:
        if not x.get("close"):
            continue
        b = next((b for b, (lo, hi) in zip(bk, BUCKETS) if lo <= x["score"] < hi), None)
        out.append({"code": x["code"], "name": x.get("name", ""), "score": x["score"], "entry": x["close"],
                    "stop": round(x["close"] * (1 - pcfg["stop_loss"]), 2),
                    "target": round(x["close"] * (1 + pcfg["take_profit"]), 2),
                    "hist_win_5d": b and b["d5"].get("win_rate"), "hist_avg_5d": b and b["d5"].get("avg_ret"),
                    "hist_win_20d": b and b["d20"].get("win_rate"), "hist_avg_20d": b and b["d20"].get("avg_ret")})
    return out


def run(end: str, years=(3, 5, 10)) -> dict:
    cfg, pcfg = H.params("scoring"), H.params("paper")
    if cfg is None or pcfg is None:
        raise SystemExit("::error::缺 params/scoring.json 或 paper.json")
    ds = H.dates("twse_price", end)[-(10 * 245 + WARMUP):]
    if len(ds) < WARMUP + 25:
        raise SystemExit(f"::error::歷史資料只有 {len(ds)} 個交易日，請先跑 data-backfill")
    p = P.build(ds)
    sigs = daily_scores(p, cfg)
    thr = cfg.get("push_threshold", 0)
    fr = fwd_returns(p, sigs, thr)
    n = len(ds)
    split = WARMUP + int((n - WARMUP) * 0.7)
    res = {"end": end, "days": n - WARMUP, "data_start": ds[WARMUP], "threshold": thr, "periods": {}}
    for y in years:
        i0 = max(WARMUP, n - y * 245)
        if y > 3 and i0 == WARMUP and n - WARMUP < (y - 1) * 245:
            continue  # 資料不足此年數
        b = simulate(p, sigs, pcfg, i0, n)
        sub = fr[fr.i >= i0] if not fr.empty else fr
        res["periods"][f"{y}y"] = {"label": f"{y} 年" if n - i0 >= y * 245 * 0.95 else f"{y} 年（資料僅 {(n - i0) / 245:.1f} 年）",
                                   "portfolio": curve_metrics(b, pcfg["capital"]),
                                   "signals_5d": agg(sub, 5), "signals_20d": agg(sub, 20),
                                   "by_kind": {k: {"d5": agg(sub[sub.kind == k], 5), "d20": agg(sub[sub.kind == k], 20)}
                                               for k in ("stock", "etf")} if not sub.empty else {},
                                   "curve": b.curve[:: max(1, len(b.curve) // 400)] + b.curve[-1:],
                                   "trades_sample": b.trades[-30:]}
    tr = fr[fr.i < split] if not fr.empty else fr
    va = fr[fr.i >= split] if not fr.empty else fr
    res["train_valid"] = {"train": {"from": ds[WARMUP], "d5": agg(tr, 5), "d20": agg(tr, 20)},
                          "valid": {"from": ds[split], "d5": agg(va, 5), "d20": agg(va, 20)}}
    res["buckets"] = buckets(fr)
    lst = H.read_json("signals/short/latest.json") or {}
    res["advice"] = advice(lst.get("stocks", []) + lst.get("etfs", []), res["buckets"], pcfg)
    return res


def to_md(r: dict) -> str:
    L = [f"# 訊號回測 {r['end']}", "", f"資料起點 {r['data_start']}，共 {r['days']} 交易日；門檻 {r['threshold']} 分", "",
         "| 期間 | 模擬總報酬 | 年化 | 最大回撤 | 交易數 | 勝率 | 0050 同期 | 0050 年化 | 0050 回撤 |", "|---|---|---|---|---|---|---|---|---|"]
    for k, v in r["periods"].items():
        m = v["portfolio"]
        L.append(f"| {v['label']} | {m['total_return']}% | {m['cagr']}% | {m['max_drawdown']}% | {m['trades']} | "
                 f"{m['win_rate']}% | {m['bench_return']}% | {m['bench_cagr']}% | {m['bench_mdd']}% |")
    tv = r["train_valid"]
    L += ["", "## 前段／後段（避免過度最佳化）", "", "| 段 | 起 | 5日勝率 | 5日平均 | 20日勝率 | 20日平均 |", "|---|---|---|---|---|---|"]
    for k in ("train", "valid"):
        x = tv[k]
        L.append(f"| {'前段' if k == 'train' else '後段'} | {x['from']} | {x['d5'].get('win_rate')}% | {x['d5'].get('avg_ret')}% | "
                 f"{x['d20'].get('win_rate')}% | {x['d20'].get('avg_ret')}% |")
    L += ["", "## 分數級距", "", "| 分數 | 次數 | 5日勝率 | 5日平均 | 20日勝率 | 20日平均 |", "|---|---|---|---|---|---|"]
    for b in r["buckets"]:
        L.append(f"| {b['range']} | {b['d5'].get('n')} | {b['d5'].get('win_rate')}% | {b['d5'].get('avg_ret')}% | "
                 f"{b['d20'].get('win_rate')}% | {b['d20'].get('avg_ret')}% |")
    return "\n".join(L) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--end")
    a = ap.parse_args(argv)
    end = a.end or H.dates("twse_price")[-1]
    r = run(end)
    H.write_json("backtest/signals.json", r)
    (H.root() / "backtest" / "signals.md").write_text(to_md(r), "utf-8")
    db = store.firestore()
    if db is not None:
        db.collection(store.col("backtest")).document("signals").set(r)
        alloc = H.read_json(f"backtest/{max(x.name for x in (H.root() / 'backtest').glob('*-report.json'))}") \
            if list((H.root() / "backtest").glob("*-report.json")) else None
        if alloc:
            db.collection(store.col("backtest")).document("alloc").set(alloc)
    print(f"訊號回測完成（{r['days']} 交易日），結果在私人 repo backtest/signals.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
