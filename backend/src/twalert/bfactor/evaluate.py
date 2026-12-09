"""B 規則：每個新因子先用十年資料回測，有效才納入評分，無效只顯示。
判斷標準在私人 params/b_factors.json：
{"horizon": 持有日, "every": 取樣間隔, "min_dates": 最少取樣日, "min_t": t 值下限, "min_excess": 超額報酬下限(%),
 "market_min_spread": 綠燈減紅燈 20 日報酬下限(%), "sign": {"因子": 預期方向 1/-1}}
結果寫私人 factor/b_eval.json（＝固定評分方式，重跑才會改）與 Firestore twsa_backtest/bfactors。
python -m twalert.bfactor.evaluate"""
from __future__ import annotations
import sys
from datetime import datetime

import numpy as np
import pandas as pd

from .. import history as H
from ..data import store
from ..factor import panel as FP
from . import market as M
from . import matrices as X


def fwd(adj: pd.DataFrame, h: int) -> pd.DataFrame:
    """t 收盤訊號、t+1 收盤進場、持有 h 日。"""
    return adj.shift(-1 - h) / adj.shift(-1) - 1


def eval_matrix(f: pd.DataFrame, ret: pd.DataFrame, univ: pd.DataFrame, sign: int, every: int, binary: bool) -> dict:
    ex = []
    idx = [d for d in f.index[::every] if d in ret.index]
    for d in idx:
        u = univ.loc[d] & ret.loc[d].notna() & f.loc[d].notna()
        if u.sum() < 50:
            continue
        x, r = f.loc[d][u] * sign, ret.loc[d][u]
        if binary:
            sel = x > 0
        else:
            sel = x >= x.quantile(0.8)
        if sel.sum() < 5:
            continue
        ex.append(float(r[sel].mean() - r.mean()))
    s = pd.Series(ex, dtype=float)
    t = float(s.mean() / s.std(ddof=1) * np.sqrt(len(s))) if len(s) > 2 and s.std(ddof=1) > 0 else float("nan")
    return {"n_dates": int(len(s)), "excess": round(float(s.mean() * 100), 3) if len(s) else None,
            "t": round(t, 2) if np.isfinite(t) else None, "hit": round(float((s > 0).mean() * 100), 1) if len(s) else None}


def judge(r: dict, cfg: dict) -> tuple[bool, str]:
    if r["n_dates"] < cfg["min_dates"]:
        return False, f"資料不足（{r['n_dates']} 個取樣日 < {cfg['min_dates']}），只顯示"
    ok = (r["t"] or 0) >= cfg["min_t"] and (r["excess"] or 0) >= cfg["min_excess"]
    return ok, ("有效，納入評分" if ok else f"無效（超額 {r['excess']}%、t={r['t']}），只顯示")


def run() -> dict:
    cfg = H.params("b_factors")
    if not cfg:
        raise SystemExit("::error::缺 params/b_factors.json")
    p = FP.load(H.root())
    h, every = cfg["horizon"], cfg["every"]
    ret = fwd(p.adj, h)
    fcfg = H.params("factor") or {}
    univ = (FP.adv(p, fcfg.get("adv_days", 20)) >= fcfg.get("min_adv", 0)) & p.traded
    sg = cfg.get("sign", {})
    ds = [d.strftime("%Y%m%d") for d in p.dates]
    fx = X.series_fx(ds)
    fx.index = p.dates
    out = {}
    mats = {"fcost_gap": (X.fcost_gap(p.fnet, p.close), False),
            "rev_fbuy": (X.rev_fbuy(FP.revenue_yoy(p, 1) * 100, p.fnet), False) if p.revenue is not None else None,
            "fx_fbuy": (X.fx_fbuy(fx, p.fnet), True) if fx.notna().sum() > 250 else None}
    have_margin = len(H.dates("twse_margin")) > 250
    if have_margin:
        mg = X.margin_matrix(ds)
        mg.index = p.dates
        vol = p.value / p.close.where(p.close > 0)
        mats["margin_chg"] = (X.margin_chg(mg.reindex(columns=p.close.columns), vol), False)
    else:
        mats["margin_chg"] = None
    w = X.tdcc_weeks(ds[-1])
    if len(w) > 2:
        w.index = pd.to_datetime(w.index, format="%Y%m%d", errors="coerce")
        bc = (w - w.shift(1)).reindex(p.dates, method="ffill").reindex(columns=p.close.columns)
        mats["big_chg"] = (bc, False)
    else:
        mats["big_chg"] = None
    for k, v in mats.items():
        if v is None:
            r = {"n_dates": 0, "excess": None, "t": None, "hit": None}
        else:
            r = eval_matrix(v[0], ret, univ, int(sg.get(k, 1)), every, v[1])
        r["valid"], r["verdict"] = judge(r, cfg)
        out[k] = r
    # B1 大盤燈號：0050 未來 h 日報酬依燈號分組
    mk = {"n_dates": 0, "valid": False, "verdict": "資料不足，只顯示"}
    mcfg = H.params("market")
    if mcfg and "0050" in p.adj:
        try:
            sp = M.sp_series(p.dates[0].date())
            fut = X.series_fut(ds)
            lights = M.history_lights(ds, fut, X.series_fx(ds), sp, mcfg)
            r50 = fwd(p.adj[["0050"]], h)["0050"]
            r50.index = ds
            df = pd.DataFrame({"c": lights, "r": r50}).dropna().iloc[::every]
            byc = {c: {"n": int((df.c == c).sum()), "avg": round(float(df.r[df.c == c].mean() * 100), 2) if (df.c == c).any() else None}
                   for c in M.COLORS}
            spread = (byc["green"]["avg"] - byc["red"]["avg"]) if byc["green"]["avg"] is not None and byc["red"]["avg"] is not None else None
            ok = spread is not None and spread >= cfg["market_min_spread"] and min(byc["green"]["n"], byc["red"]["n"]) >= cfg["min_dates"] // 5
            mk = {"n_dates": int(len(df)), "by_color": byc, "spread": spread, "valid": bool(ok),
                  "verdict": "有效，紅黃燈打折買進分數" if ok else "無效或資料不足，只顯示燈號"}
        except Exception as e:  # noqa: BLE001
            mk["verdict"] = f"計算失敗：{str(e)[:120]}"
    out["market"] = mk
    res = {"date": datetime.now().strftime("%Y%m%d"), "horizon": h, "factors": out,
           "data": {"from": ds[0], "to": ds[-1]}}
    return res


def to_md(r: dict) -> str:
    L = [f"# 新因子回測（B 規則）{r['date']}", "", f"資料 {r['data']['from']}–{r['data']['to']}，持有 {r['horizon']} 日", "",
         "| 因子 | 取樣日 | 超額% | t | 勝率% | 判定 |", "|---|---|---|---|---|---|"]
    for k, v in r["factors"].items():
        L.append(f"| {k} | {v.get('n_dates')} | {v.get('excess', v.get('spread'))} | {v.get('t')} | {v.get('hit')} | {v['verdict']} |")
    return "\n".join(L) + "\n"


def main(argv=None) -> int:
    r = run()
    H.write_json("factor/b_eval.json", r)
    (H.root() / "factor" / "b_eval.md").write_text(to_md(r), "utf-8")
    db = store.firestore()
    if db is not None:
        db.collection(store.col("backtest")).document("bfactors").set(r)
    print("新因子回測完成，結果在私人 repo factor/b_eval.md（公開日誌不印績效）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
