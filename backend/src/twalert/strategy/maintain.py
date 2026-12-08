"""模組8：策略維運（每週）。
1. 健康度：近期（window 交易日）訊號 5 日勝率 vs 全期回測勝率，低於 gap_pp 個百分點即提醒
2. 自動重新回測：前段找條件、近期驗證 → 找出失效指標（拿掉反而變好）、建議新門檻／停損／停利
3. 建議寫入私人 repo params/suggested/，由使用者決定是否採用（執行 adopt-params workflow）
參數：params/maintenance.json {"window", "min_signals", "gap_pp", "grid": {"threshold": [...], "stop_loss": [...], "take_profit": [...]}}
python -m twalert.strategy.maintain [--end YYYYMMDD]"""
from __future__ import annotations
import argparse
import copy
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

from .. import history as H
from ..backtest import signals_bt as BT
from ..data import store
from ..notify.push import send
from ..signals import panel as P

TZ = ZoneInfo("Asia/Taipei")


def evaluate(p, cfg, pcfg, i0, i1, thr):
    sigs = BT.daily_scores(p, cfg, start=max(BT.WARMUP, i0 - 0))
    sigs = {i: v for i, v in sigs.items() if i0 <= i < i1}
    fr = BT.fwd_returns(p, sigs, thr)
    b = BT.simulate(p, sigs, pcfg, i0, i1)
    return BT.agg(fr, 5), BT.curve_metrics(b, pcfg["capital"]), sigs


def run(end: str) -> dict:
    cfg, pcfg, mcfg = H.params("scoring"), H.params("paper"), H.params("maintenance")
    if not (cfg and pcfg and mcfg):
        raise SystemExit("::error::缺 params/scoring.json、paper.json 或 maintenance.json")
    ds = H.dates("twse_price", end)[-(3 * 245 + BT.WARMUP):]
    p = P.build(ds)
    n, w = len(ds), mcfg["window"]
    v0 = max(BT.WARMUP + 20, n - w)
    thr = cfg.get("push_threshold", 0)
    base = (H.read_json("backtest/signals.json") or {}).get("periods", {})
    full = next(iter(base.values()), {}).get("signals_5d", {}) if base else {}
    sigs_all = BT.daily_scores(p, cfg)
    recent = BT.agg(BT.fwd_returns(p, {i: s for i, s in sigs_all.items() if i >= v0}, thr), 5)
    rep = {"date": end, "window": w, "recent_5d": recent, "backtest_5d": full, "alert": False}
    if full.get("win_rate") is not None and recent.get("n", 0) >= mcfg["min_signals"]:
        rep["alert"] = recent["win_rate"] < full["win_rate"] - mcfg["gap_pp"]
    # 失效指標：拿掉單一指標（權重 0）後，近期驗證平均報酬是否變好
    weak = []
    for kind in ("stock", "etf"):
        for k in cfg[kind]["features"]:
            c2 = copy.deepcopy(cfg)
            c2[kind]["features"][k][0] = 0
            s2 = BT.daily_scores(p, c2, start=v0)
            a2 = BT.agg(BT.fwd_returns(p, s2, thr), 5)
            if a2.get("n", 0) >= mcfg["min_signals"] and recent.get("avg_ret") is not None \
                    and a2["avg_ret"] > recent["avg_ret"] + 0.2:
                weak.append({"kind": kind, "feature": k, "avg_ret_without": a2["avg_ret"], "win_without": a2["win_rate"]})
    rep["weak_features"] = weak
    # 參數搜尋：前段找最佳，近期驗證
    g = mcfg["grid"]
    best = None
    tr = {i: s for i, s in sigs_all.items() if i < v0}
    va = {i: s for i, s in sigs_all.items() if i >= v0}
    for t in g["threshold"]:
        for sl in g["stop_loss"]:
            for tp in g["take_profit"]:
                pc = {**pcfg, "stop_loss": sl, "take_profit": tp, "entry_min_score": t}
                mt = BT.curve_metrics(BT.simulate(p, tr, pc, BT.WARMUP, v0), pc["capital"]) if v0 > BT.WARMUP + 40 else None
                mv = BT.curve_metrics(BT.simulate(p, va, pc, v0, n), pc["capital"])
                key = (mt or mv)["total_return"]
                if best is None or key > best["train_ret"]:
                    best = {"threshold": t, "stop_loss": sl, "take_profit": tp, "train_ret": key,
                            "valid_ret": mv["total_return"], "valid_mdd": mv["max_drawdown"], "valid_trades": mv["trades"]}
    cur = BT.curve_metrics(BT.simulate(p, va, pcfg, v0, n), pcfg["capital"])
    rep["current_valid"] = {"total_return": cur["total_return"], "max_drawdown": cur["max_drawdown"], "trades": cur["trades"]}
    rep["suggestion"] = best
    rep["improves"] = bool(best and best["valid_ret"] > cur["total_return"])
    return rep


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--end")
    a = ap.parse_args(argv)
    end = a.end or H.dates("twse_price")[-1]
    rep = run(end)
    rep["generated_at"] = datetime.now(TZ).isoformat(timespec="seconds")
    H.write_json("backtest/health.json", rep)
    if rep["improves"]:
        s = rep["suggestion"]
        sc, pc = H.params("scoring"), H.params("paper")
        sc["push_threshold"] = s["threshold"]
        for k in ("stock", "etf"):
            for f in rep["weak_features"]:
                if f["kind"] == k:
                    sc[k]["features"][f["feature"]][0] = 0
        pc.update({"stop_loss": s["stop_loss"], "take_profit": s["take_profit"], "entry_min_score": s["threshold"]})
        H.write_json("params/suggested/scoring.json", sc)
        H.write_json("params/suggested/paper.json", pc)
    db = store.firestore()
    if db is not None:
        db.collection(store.col("strategy")).document("health").set(rep)
    r, f = rep["recent_5d"], rep["backtest_5d"]
    L = [f"近 {rep['window']} 日訊號 5 日勝率：{r.get('win_rate', '-')}%（{r.get('n', 0)} 筆）",
         f"回測全期 5 日勝率：{f.get('win_rate', '-')}%"]
    if rep["weak_features"]:
        L.append("疑似失效指標：" + "、".join(f"{x['kind']}/{x['feature']}" for x in rep["weak_features"]))
    if rep["improves"]:
        s = rep["suggestion"]
        L += [f"建議新參數：門檻 {s['threshold']}、停損 {s['stop_loss']:.0%}、停利 {s['take_profit']:.0%}",
              f"近期驗證報酬 {s['valid_ret']}%（目前參數 {rep['current_valid']['total_return']}%）",
              "要採用：GitHub → Actions → adopt-params → Run workflow"]
    if rep["alert"] or rep["improves"]:
        send("strategy", "⚠️ 策略健康度提醒" if rep["alert"] else "💡 策略參數建議", L)
    else:
        print("策略健康度正常")
    return 0


if __name__ == "__main__":
    sys.exit(main())
