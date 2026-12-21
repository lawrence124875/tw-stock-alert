"""模組5：盤中監控（Actions 每 15 分鐘，09:00–13:30）。
名單內標的：盤後分數過門檻 ＋ 盤中多項確認同時成立 → 推播（同一檔一天一次）。
確認項與門檻在私人 repo params/intraday.json：
{"min_base_score", "min_confirm", "price_chg_min", "vol_pace_min", "fut_chg_min", "adr_premium_min", "us_chg_min"}
python -m twalert.intraday.monitor [--dry]"""
from __future__ import annotations
import argparse
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

from .. import history as H
from ..data import store
from ..notify.push import send
from . import quotes as Q

TZ = ZoneInfo("Asia/Taipei")
US = {"TSM": "台積電 ADR", "NVDA": "輝達", "^SOX": "費半"}


def elapsed_frac(now: datetime) -> float:
    m = (now.hour - 9) * 60 + now.minute
    return min(max(m / 270, 0.05), 1.0)


def market_snapshot(quotes: dict, fut, usq: dict, fx: float | None) -> dict:
    tw = quotes.get("t00") or {}
    snap = {"taiex": tw.get("price"), "taiex_chg_pct": (tw["price"] / tw["prev"] - 1) * 100 if tw.get("price") and tw.get("prev") else None,
            "fut": fut, "us": usq, "fx": fx}
    tsm, t2330 = usq.get("TSM"), quotes.get("2330")
    if tsm and t2330 and t2330.get("price") and fx:
        snap["adr_premium_pct"] = (tsm["price"] * fx / 5 / t2330["price"] - 1) * 100  # 1 ADR = 5 股
    return snap


def confirmations(item: dict, q: dict, snap: dict, frac: float, cfg: dict) -> list[str]:
    ok = []
    if q.get("price") and q.get("prev"):
        chg = (q["price"] / q["prev"] - 1) * 100
        if chg >= cfg["price_chg_min"]:
            ok.append(f"盤中漲 {chg:+.2f}%")
    v20 = (item.get("features") or {}).get("value20")
    if v20 and item.get("close") and q.get("vol_lots") is not None:
        avg_lots = v20 * 1e8 / item["close"] / 1000
        pace = q["vol_lots"] / (avg_lots * frac) if avg_lots else 0
        if pace >= cfg["vol_pace_min"]:
            ok.append(f"量能 {pace:.1f} 倍")
    fut = snap.get("fut")
    if fut and fut["chg_pct"] >= cfg["fut_chg_min"]:
        ok.append(f"台指期 {fut['chg_pct']:+.2f}%")
    if (p := snap.get("adr_premium_pct")) is not None and p >= cfg["adr_premium_min"]:
        ok.append(f"ADR 溢價 {p:+.2f}%")
    us = [v["chg_pct"] for v in (snap.get("us") or {}).values() if v]
    if us and min(us) >= cfg["us_chg_min"]:
        ok.append("美股隔夜盤皆上漲")
    return ok


def flow_split(items, quotes, usq, frac) -> dict:
    """資金分流觀察：名單台股量能倍數 vs 台積電 ADR 量能。"""
    paces = []
    for it in items:
        q, v20 = quotes.get(it["code"]) or {}, (it.get("features") or {}).get("value20")
        if v20 and it.get("close") and q.get("vol_lots") is not None:
            paces.append(q["vol_lots"] / (v20 * 1e8 / it["close"] / 1000 * frac))
    return {"tw_pace": round(sum(paces) / len(paces), 2) if paces else None,
            "adr_volume": (usq.get("TSM") or {}).get("volume")}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry", action="store_true", help="不推播、不寫入")
    a = ap.parse_args(argv)
    now = datetime.now(TZ)
    cfg = H.params("intraday")
    lst = H.read_json("signals/short/latest.json")
    if cfg is None or not lst or not lst.get("data_ok", True):
        print("無盤中參數或今日名單，結束")
        return 0
    items = lst["stocks"] + lst["etfs"]
    keys = [Q.key(x["code"], x.get("market", "")) for x in items] + ["tse_t00.tw", "tse_2330.tw"]
    try:
        quotes = Q.mis(keys)
    except Exception as e:  # 證交所 MIS 暫時異常：本輪略過，排程 15 分鐘後再試，不算失敗
        print(f"[mis] 暫時無法取得報價，本輪略過：{str(e)[:160]}")
        return 0
    tw = quotes.get("t00") or {}
    if tw.get("date") != now.strftime("%Y%m%d"):
        print(f"今日非交易日（MIS 日期 {tw.get('date')}），結束")
        return 0
    try:
        fut = Q.taifex_tx()
    except Exception as e:
        print(f"[taifex] {str(e)[:120]}")
        fut = None
    usq = {}
    for s in US:
        try:
            usq[s] = Q.us(s)
        except Exception as e:
            print(f"[us] {s} {str(e)[:80]}")
    fx = (lst.get("market") or {}).get("fx")
    snap = market_snapshot(quotes, fut, usq, fx)
    frac = elapsed_frac(now)
    snap["flow_split"] = flow_split(items, quotes, usq, frac)
    snap["time"] = now.isoformat(timespec="minutes")
    ymd = now.strftime("%Y%m%d")
    db = None if a.dry else store.firestore()
    pushed, fills = set(), []
    if db is not None:
        doc = db.collection(store.col("intraday")).document(ymd).get()
        old = (doc.to_dict() or {}) if doc.exists else {}
        pushed, fills = set(old.get("pushed", [])), old.get("fills", [])
    hits, rows = [], []
    for it in items:
        q = quotes.get(it["code"]) or {}
        conf = confirmations(it, q, snap, frac, cfg)
        rows.append({"code": it["code"], "name": it["name"], "score": it["score"], "price": q.get("price"),
                     "chg_pct": round((q["price"] / q["prev"] - 1) * 100, 2) if q.get("price") and q.get("prev") else None,
                     "confirm": conf})
        if it["score"] >= cfg["min_base_score"] and len(conf) >= cfg["min_confirm"] and it["code"] not in pushed:
            hits.append((it, q, conf))
    for it, q, conf in hits:
        lines = [f"{it['code']} {it['name']}　現價 {q.get('price')}",
                 f"盤後分數 {it['score']:.0f}｜" + "、".join(it.get("details", [])[:3]),
                 "盤中確認：" + "、".join(conf)] + it.get("notes", [])
        hi = (H.params("notify") or {}).get("min_score", 0)
        if not a.dry:  # C6：只有高分訊號推 Telegram，其餘只進 App 通知紀錄
            send("intraday", f"🔔 盤中訊號 {it['code']} {it['name']}", lines, {"code": it["code"]}, tg=it["score"] >= hi)
        pushed.add(it["code"])
        # A3／A4：虛擬帳戶以通知當下價格（盤後再加滑價）成交，並記錄事後追蹤
        fills.append({"code": it["code"], "name": it["name"], "score": it["score"], "price": q.get("price"),
                      "time": snap["time"], "details": it.get("details", [])[:6], "industry": it.get("industry", "")})
        print("推播", it["code"], conf)
    if db is not None:
        db.collection(store.col("intraday")).document(ymd).set(
            {"pushed": sorted(pushed), "fills": fills, "updated": snap["time"]}, merge=True)
        db.collection(store.col("intraday")).document("latest").set({**snap, "items": rows})
    print(f"盤中檢查完成：{len(items)} 檔，推播 {len(hits)} 則")
    return 0


if __name__ == "__main__":
    sys.exit(main())
