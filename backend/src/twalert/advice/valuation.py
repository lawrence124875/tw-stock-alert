"""長線估值與基本面資料：月底本益比／殖利率／股價淨值比、ROE（近四季）、月營收年增。
・估值：私人 repo raw/{twse,tpex}_valuation（每日抓取＋本模組 --backfill 只補每月最後交易日）
・ROE、月營收：優先讀因子回測的 factor/panel/{fin,revenue}_<年>.parquet（含公布可用日）；
  沒有時 ROE 以 股價淨值比 ÷ 本益比 推估（＝近四季 EPS ÷ 每股淨值），月營收用每日存下的最新一期累積
python -m twalert.advice.valuation --backfill 2015-01 2026-11"""
from __future__ import annotations
import argparse
import sys
from datetime import date, timedelta

import pandas as pd

from .. import history as H
from ..data import sources as S
from ..data import store
from ..data.guard import to_num
from ..signals.panel import code_of

SRC = ("twse_valuation", "tpex_valuation")


def _num(r, *keys):
    for k in keys:
        if k in r and (v := to_num(r[k])) is not None:
            return v
    return None


def monthly() -> dict[str, pd.DataFrame]:
    """{"pe","yield","pb"}：DataFrame(index=月底日期 Timestamp, columns=代號)。每月取最後一個有資料的檔。"""
    files = {}
    for src in SRC:
        for d in H.dates(src):
            files.setdefault(d[:6], {}).setdefault(src, d)
            files[d[:6]][src] = max(files[d[:6]][src], d)
    recs = {k: {} for k in ("pe", "yield", "pb")}
    for ym, by in sorted(files.items()):
        t = pd.Timestamp(max(by.values()))
        for src, d in by.items():
            for r in H.load(src, d):
                c = code_of(r)
                if not c:
                    continue
                for k, keys in (("pe", ("本益比",)), ("yield", ("殖利率(%)", "殖利率")), ("pb", ("股價淨值比",))):
                    v = _num(r, *keys)
                    if v is not None and v > 0:
                        recs[k].setdefault(t, {})[c] = v
    return {k: pd.DataFrame.from_dict(v, orient="index").sort_index() for k, v in recs.items()}


def _parquets(prefix: str) -> pd.DataFrame | None:
    d = H.root() / "factor" / "panel"
    fs = sorted(d.glob(f"{prefix}_*.parquet")) if d.is_dir() else []
    if not fs:
        return None
    try:
        return pd.concat([pd.read_parquet(f) for f in fs], ignore_index=True)
    except Exception as e:
        print(f"[valuation] 讀 {prefix} parquet 失敗：{e}")
        return None


AVAIL = {1: (6, 1), 2: (9, 1), 3: (12, 1), 4: (4, 1)}  # 季報可用日（第4季為次年）


def roe_quarterly(val: dict[str, pd.DataFrame]) -> tuple[pd.DataFrame, str]:
    """ROE 近四季（%）：index＝可用日，columns＝代號。"""
    fin = _parquets("fin")
    if fin is not None and {"year", "season", "code", "ni_ytd", "equity"} <= set(fin.columns):
        fin = fin.sort_values(["code", "year", "season"]).copy()
        fin["code"] = fin["code"].astype(str)
        prev = fin.groupby(["code", "year"])["ni_ytd"].shift(1).fillna(0)
        fin["ni_q"] = fin["ni_ytd"] - prev.where(fin["season"] > 1, 0)
        fin["ni_4q"] = fin.groupby("code")["ni_q"].transform(lambda s: s.rolling(4, min_periods=4).sum())
        fin["roe"] = fin["ni_4q"] / fin["equity"] * 100
        fin["avail"] = [pd.Timestamp(y + (s == 4), *AVAIL[int(s)]) for y, s in zip(fin["year"], fin["season"])]
        t = fin.dropna(subset=["roe"]).pivot_table(index="avail", columns="code", values="roe", aggfunc="last")
        return t.sort_index(), "財報（近四季淨利÷權益）"
    pe, pb = val.get("pe"), val.get("pb")
    if pe is None or pe.empty or pb is None:
        return pd.DataFrame(), "無"
    roe = (pb / pe * 100).where(pe > 0)
    q = roe[[t.month in (4, 6, 9, 12) for t in roe.index]]  # 財報公布後的月底
    return q, "推估（股價淨值比÷本益比）"


def revenue_yoy() -> tuple[pd.DataFrame, str]:
    """月營收年增率（%）：index＝可用日（次月 11 日），columns＝代號。"""
    rv = _parquets("revenue")
    if rv is not None and {"ym", "code", "rev", "rev_ly"} <= set(rv.columns):
        rv = rv.copy()
        rv["code"] = rv["code"].astype(str)
        rv["yoy"] = (rv["rev"] / rv["rev_ly"] - 1) * 100
        ym = rv["ym"].astype(int)
        rv["avail"] = [pd.Timestamp(y + (m == 12), m % 12 + 1, 11) for y, m in zip(ym // 100, ym % 100)]
        return rv.pivot_table(index="avail", columns="code", values="yoy", aggfunc="last").sort_index(), "MOPS 歷史月營收"
    recs = {}
    for src in ("twse_revenue", "tpex_revenue"):
        for d in H.dates(src):
            for r in H.load(src, d):
                c = str(r.get("公司代號", "")).strip()
                v = to_num(r.get("營業收入-去年同月增減(%)"))
                ym = str(r.get("資料年月", "")).strip()
                if c and v is not None:
                    key = pd.Timestamp(d) if not ym.isdigit() else _roc_ym(ym)
                    recs.setdefault(key, {})[c] = v
    return pd.DataFrame.from_dict(recs, orient="index").sort_index(), "每日抓取的最新月營收（累積中）"


def _roc_ym(s: str) -> pd.Timestamp:
    y, m = int(s[:-2]) + 1911, int(s[-2:])
    return pd.Timestamp(y + (m == 12), m % 12 + 1, 11)


def backfill(start: str, end: str) -> int:
    """每月只補最後一個交易日（由月底往回找，最多 8 天）。"""
    y, m = map(int, start.split("-"))
    ey, em = map(int, end.split("-"))
    n = 0
    while (y, m) <= (ey, em):
        last = date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1)
        for src, fn in (("twse_valuation", S.twse_valuation), ("tpex_valuation", S.tpex_valuation)):
            if any(x[:6] == f"{y}{m:02d}" and x >= f"{y}{m:02d}20" for x in H.dates(src)):
                continue
            d = last
            for _ in range(8):
                if d.weekday() < 5:
                    try:
                        rows = fn(d)
                    except Exception as e:
                        print(f"{src} {d} 失敗：{str(e)[:80]}")
                        rows = None
                    if rows:
                        store.archive(src, d.strftime("%Y%m%d"), rows)
                        n += 1
                        print(f"{src} {d}: {len(rows)}")
                        break
                d -= timedelta(days=1)
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    print(f"估值回補完成，共 {n} 檔")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--backfill", nargs=2, metavar=("YYYY-MM", "YYYY-MM"), required=True)
    a = ap.parse_args(argv)
    return backfill(*a.backfill)


if __name__ == "__main__":
    sys.exit(main())
