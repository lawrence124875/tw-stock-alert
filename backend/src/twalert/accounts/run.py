"""A3–A5 每日盤後：三個獨立虛擬帳戶（short 短線、long 長期名單、us_etf 美股 ETF）＋訊號追蹤＋上線門檻。
・參數：私人 params/accounts.json（各帳戶 capital、max_weight、max_positions、entry_min_score、出場規則）、
  costs.json、gate.json；App 設定頁改的本金存在 Firestore twsa_settings/accounts（優先）。
・改本金：舊紀錄封存到 paper/accounts/archive/，用每日輸入紀錄以新本金重算，上線門檻重新計時。
・狀態：paper/accounts/<帳戶>.json；每日輸入（可重播）：paper/accounts/log/<帳戶>-<年月>.jsonl（按月切檔，避免整檔重寫）。
・Firestore：twsa_accounts/<帳戶>（明細）、twsa_report/latest（三帳戶摘要＋門檻＋追蹤），每天 4 次寫入。
python -m twalert.accounts.run [--date YYYYMMDD]"""
from __future__ import annotations
import argparse
import json
import sys

from .. import costs as C
from .. import history as H
from ..data import store
from ..notify.push import send
from ..signals import panel as P
from ..signals import themes as T
from . import bench as B
from . import book as K
from . import gate as G
from . import track
from .report import summarize

ACCOUNTS = {"short": "短線", "long": "長期名單", "us_etf": "美股 ETF"}


def _path(name: str) -> str:
    return f"paper/accounts/{name}.json"


def capital_overrides() -> dict:
    db = store.firestore()
    if db is None:
        return {}
    try:
        doc = db.collection(store.col("settings")).document("accounts").get()
        d = doc.to_dict() or {} if doc.exists else {}
    except Exception as e:  # noqa: BLE001
        print(f"[accounts] 讀設定失敗：{e}")
        return {}
    return {k: float(v) for k, v in d.items() if k in ACCOUNTS and isinstance(v, (int, float)) and 1e4 <= v <= 1e9}


def intraday_fills(ymd: str) -> list[dict]:
    db = store.firestore()
    if db is None:
        return H.read_json(f"signals/intraday/{ymd}.json") or []
    try:
        doc = db.collection(store.col("intraday")).document(ymd).get()
        return (doc.to_dict() or {}).get("fills", []) if doc.exists else []
    except Exception as e:  # noqa: BLE001
        print(f"[accounts] 讀盤中成交失敗：{e}")
        return []


def order(x: dict) -> dict:
    return {"code": x["code"], "name": x.get("name", ""), "score": x.get("score"), "signals": (x.get("details") or [])[:6],
            "industry": x.get("industry", ""), "themes": T.names(x["code"]), "is_etf": x["code"].startswith("00"),
            **({"price": x["price"]} if x.get("price") else {})}


def us_codes() -> set[str]:
    return set((H.params("us_etf") or {}).get("codes", {}))


def inputs(name: str, ymd: str, acfg: dict, short: dict, fills: list[dict], held: set[str]) -> dict:
    """各帳戶當日輸入：next（明日開盤買）、sell（明日開盤賣 {代號: 原因}）、intr（今日盤中成交）。"""
    us = us_codes()
    if name == "short":
        items = [x for x in short.get("stocks", []) + short.get("etfs", []) if x["code"] not in us]
        nxt = [order(x) for x in items if x["score"] >= acfg["entry_min_score"]]
        intr = [order(x) for x in fills if x["code"] not in us]
        return {"next": nxt, "sell": {}, "intr": intr}
    if name == "long":
        L = H.read_json("signals/long/latest.json") or {}
        items = L.get("stocks", []) + L.get("etfs", [])
        want = {x["code"] for x in items}
        return {"next": [order(x) for x in items], "intr": [],
                "sell": {c: "移出長期名單" for c in held if want and c not in want}}
    U = H.read_json("signals/us_etf/latest.json") or {}
    items = U.get("items", [])
    sc = {x["code"]: x["score"] for x in items}
    return {"next": [order(x) for x in items if x["score"] >= acfg["entry_min_score"]], "intr": [],
            "sell": {c: "評分轉弱" for c in held if c in sc and sc[c] < acfg.get("exit_score", acfg["entry_min_score"])}}


def log_append(name: str, rec: dict) -> None:
    p = H.root() / "paper" / "accounts" / "log" / f"{name}-{rec['d'][:6]}.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    lines = [x for x in (p.read_text("utf-8").splitlines() if p.exists() else []) if json.loads(x)["d"] != rec["d"]]
    p.write_text("".join(x + "\n" for x in lines + [json.dumps(rec, ensure_ascii=False)]), "utf-8")


def log_read(name: str) -> list[dict]:
    d = H.root() / "paper" / "accounts" / "log"
    out = []
    for p in sorted(d.glob(f"{name}-*.jsonl")) if d.is_dir() else []:
        out += [json.loads(x) for x in p.read_text("utf-8").splitlines() if x.strip()]
    return sorted(out, key=lambda r: r["d"])


def stage_cfg(g: dict | None, stage: str) -> dict:
    return {"name": stage, **((g or {}).get("stages", {}).get(stage, {}))}


def fresh(name: str, cap: float, ymd: str) -> dict:
    return {"name": name, "stage": "sim", "stage_since": ymd, "gate_start": ymd, "sim": K.new_book(cap, ymd),
            "live": None, "bench": B.init(ymd), "events": []}


def replay(st: dict, cap: float, acfg: dict, c: C.Costs, today: str) -> dict:
    """改本金：封存 → 以新本金重播每日輸入 → 門檻重新計時（回到模擬階段）。"""
    H.write_json(f"paper/accounts/archive/{st['name']}-{today}.json", st)
    new = fresh(st["name"], cap, st["sim"]["start"])
    for r in log_read(st["name"]):
        if r["d"] >= today:
            break
        day = P.day_rows(r["d"])
        K.run_day(new["sim"], r["d"], day, acfg, c, stage_cfg(None, "sim"), r["intr"], r["next"], r["sell"], r.get("bench"))
    new["bench"] = st["bench"]
    new["gate_start"] = new["stage_since"] = today
    new["events"] = st.get("events", []) + [{"d": today, "type": "capital",
                                              "why": f"本金 {st['sim']['capital']:,.0f} → {cap:,.0f}，舊紀錄已封存、重新計算，門檻重新計時"}]
    return new


def run_account(name: str, ymd: str, acfg: dict, g: dict | None, c: C.Costs, cap: float, short: dict,
                fills: list[dict], day: dict) -> tuple[dict, list[str]]:
    msgs = []
    st = H.read_json(_path(name))
    if st is None:
        st = fresh(name, cap, ymd)
    elif abs(st["sim"]["capital"] - cap) > 0.5:
        st = replay(st, cap, acfg, c, ymd)
        msgs.append(f"【{ACCOUNTS[name]}】{st['events'][-1]['why']}")
    if st["sim"]["curve"] and st["sim"]["curve"][-1]["d"] >= ymd:
        return st, msgs
    held = {p["code"] for p in st["sim"]["positions"]} | {p["code"] for p in (st.get("live") or {}).get("positions", [])}
    inp = inputs(name, ymd, acfg, short, fills, held)
    bench = B.step(st["bench"], (day.get(B.BENCH) or {}).get("close"))
    log_append(name, {"d": ymd, **inp, "bench": bench})
    K.run_day(st["sim"], ymd, day, acfg, c, stage_cfg(g, "sim"), inp["intr"], inp["next"], inp["sell"], bench)
    if st.get("live"):
        K.run_day(st["live"], ymd, day, acfg, c, stage_cfg(g, st["stage"]), inp["intr"], inp["next"], inp["sell"], bench)
    if g:
        ev = G.evaluate(st, ymd, g)
        if ev:
            if ev["to"] == "small" and not st.get("live"):
                st["live"] = K.new_book(cap, ymd)
            if ev["to"] == "sim":
                st["live"] = None
            up = G.ORDER.index(ev["to"]) > G.ORDER.index(ev["from"])
            send("strategy", f"{'⬆️ 升級' if up else '⬇️ 降級'}【{ACCOUNTS[name]}】{G.LABEL[ev['from']]} → {G.LABEL[ev['to']]}",
                 [f"・{r}" for r in ev["reasons"]] + ["（虛擬帳戶，App 不下單）"])
    H.write_json(_path(name), st)
    return st, msgs


def doc(st: dict) -> dict:
    sim = st["sim"]
    cur = sim["curve"]
    step = max(1, len(cur) // 400)
    out = {"name": st["name"], "label": ACCOUNTS[st["name"]], "stage": st["stage"], "stage_label": G.LABEL[st["stage"]],
           "stage_since": st["stage_since"], "gate_start": st["gate_start"],
           "summary": summarize(sim), "positions": sim["positions"], "trades": sim["trades"][-100:][::-1],
           "curve": cur[::step] + cur[-1:] if cur else [], "pending": sim.get("pending", [])[:10],
           "checklist": {k: [{"item": a, "ok": b, "value": v} for a, b, v in L] for k, L in (st.get("checklist") or {}).items()},
           "events": st.get("events", [])[-20:]}
    if st.get("live"):
        out["live"] = {"summary": summarize(st["live"]), "positions": st["live"]["positions"],
                       "trades": st["live"]["trades"][-50:][::-1]}
    return out


def daily(ymd: str, short: dict) -> dict:
    cfg = H.params("accounts")
    if not cfg:
        print("[accounts] 無 params/accounts.json，略過")
        return {}
    g, c, over = H.params("gate"), C.load(), capital_overrides()
    day = P.day_rows(ymd)
    fills = intraday_fills(ymd)
    hi = (H.params("notify") or {}).get("min_score", short.get("push_threshold") or 0)
    track.add([{"d": ymd, "code": x["code"], "name": x.get("name"), "price": x.get("price"), "src": "盤中",
                "score": x.get("score")} for x in fills] +
              [{"d": ymd, "code": x["code"], "name": x.get("name"), "price": x.get("close"), "src": "盤後",
                "score": x.get("score")} for x in short.get("stocks", []) + short.get("etfs", []) if x["score"] >= hi])
    tr = track.update(ymd)
    docs, msgs = {}, []
    for name in ACCOUNTS:
        if name not in cfg:
            continue
        cap = over.get(name, cfg[name]["capital"])
        st, m = run_account(name, ymd, cfg[name], g, c, cap, short, fills, day)
        docs[name], msgs = doc(st), msgs + m
    rep = {"date": ymd, "track": tr, "accounts": {k: {"label": v["label"], "stage": v["stage"], "stage_label": v["stage_label"],
                                                       **{x: v["summary"].get(x) for x in ("equity", "capital", "total_return", "cagr",
                                                                                           "max_drawdown", "trade_win_rate", "trade_profit_factor",
                                                                                           "trade_n", "bench_bh", "bench_trend")}}
                                                  for k, v in docs.items()}}
    H.write_json("paper/accounts/report.json", rep)
    db = store.firestore()
    if db is not None:
        for k, v in docs.items():
            db.collection(store.col("accounts")).document(k).set(json.loads(json.dumps(v, default=str)))
        db.collection(store.col("report")).document("latest").set(json.loads(json.dumps(rep, default=str)))
    return {"report": rep, "docs": docs, "msgs": msgs}


def summary_lines(o: dict) -> list[str]:
    if not o.get("report"):
        return []
    L = ["【虛擬帳戶】"] + o.get("msgs", [])
    for k, v in o["report"]["accounts"].items():
        bh = (v.get("bench_bh") or {}).get("total_return")
        L.append(f"{v['label']}（{v['stage_label']}）淨值 {v['equity']:,.0f}｜{v['total_return']:+.2f}%｜0050 {bh if bh is not None else '-'}%")
    return L


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date")
    a = ap.parse_args(argv)
    ymd = a.date or (H.dates("twse_price") or [None])[-1]
    short = H.read_json("signals/short/latest.json") or {}
    o = daily(ymd, short if short.get("date") == ymd else {"stocks": [], "etfs": []})
    print("\n".join(summary_lines(o)) or "無帳戶參數")
    return 0


if __name__ == "__main__":
    sys.exit(main())
