"""每日盤後抓取：python -m twalert.data.run [--date YYYY-MM-DD] [--only a,b] [--backfill 起 迄]"""
from __future__ import annotations
import argparse
import os
import sys
import time
import traceback
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from . import store
from .guard import check
from .notify import telegram
from .sources import BY_NAME, SOURCES, Source

TZ = ZoneInfo("Asia/Taipei")
SECRETS = ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "FIREBASE_SERVICE_ACCOUNT", "DATA_REPO_TOKEN")

RETRY_WAIT = 60  # 秒；全部抓完後，連線失敗的來源再補抓一次前的等待


def fetch_lagged(s: Source, d: date, tries: int = 5) -> list[dict] | None:
    """晚間公布的來源：由 d 往前找最近已公布的交易日，並標記資料日期。"""
    last_err = None
    for _ in range(tries):
        try:
            rows = s.fetch(d)
        except Exception as e:  # 「查詢日期大於可查詢最大日期」等
            rows, last_err = None, e
        if rows:
            return [{**r, "資料日期": f"{d:%Y%m%d}"} for r in rows]
        d -= timedelta(days=1)
        while d.weekday() >= 5:
            d -= timedelta(days=1)
    if last_err:
        raise last_err
    return None


def run_source(s: Source, d: date, hist: list[dict], *, to_fs: bool = True, lagged: bool = True) -> dict:
    """lagged=False（回補）：晚公布來源也只抓當天，避免把前一日資料存成假日。"""
    ymd = d.strftime("%Y%m%d")
    try:
        rows = fetch_lagged(s, d) if (s.lag and lagged) else s.fetch(d)
    except Exception as e:  # 抓取失敗
        traceback.print_exc()
        return {"ok": False, "rows": 0, "issues": [f"抓取失敗：{str(e)[:200]}"]}
    if rows is None:
        return {"ok": False, "rows": 0, "issues": ["當日無資料（尚未公布或來源異常）"]}
    issues = check(rows, s.rule, store.prev_rows(hist, s.name, ymd))
    if not issues:
        store.archive(s.name, ymd, rows)
        if to_fs:
            try:
                store.put_rows(ymd, s.name, rows)
            except Exception as e:
                issues.append(f"Firestore 寫入失敗：{str(e)[:200]}")
    return {"ok": not issues, "rows": len(rows), "issues": issues}


def daily(d: date, names: list[str] | None = None, ping: bool = False) -> int:
    ymd = d.strftime("%Y%m%d")
    hist = store.load_health()
    srcs = [BY_NAME[n] for n in names] if names else SOURCES
    # 以上市收盤行情判斷是否為交易日
    probe = run_source(BY_NAME["twse_price"], d, hist)
    if probe["issues"] == ["當日無資料（尚未公布或來源異常）"] and not names:
        rec = {"date": ymd, "holiday": True, "data_ok": False, "sources": {},
               "run_at": datetime.now(TZ).isoformat(timespec="seconds")}
        store.append_health(rec)
        summary(rec, hist, [])
        print(f"{ymd} 非交易日或尚未公布，結束。")
        return 0
    results = {"twse_price": probe} if (not names or "twse_price" in names) else {}
    for s in srcs:
        if s.name not in results:
            results[s.name] = run_source(s, d, hist)
            print(f"{s.name}: {results[s.name]}")
    failed = [s for s in srcs if any("抓取失敗" in i for i in results[s.name]["issues"])]
    if failed:  # 對方網站暫時斷線：等一下再補抓一次，仍失敗才算異常
        time.sleep(RETRY_WAIT)
        for s in failed:
            results[s.name] = run_source(s, d, hist)
            print(f"補抓 {s.name}: {results[s.name]}")
    data_ok = all(results[s.name]["ok"] for s in srcs if s.critical and s.name in results)
    rec = {"date": ymd, "holiday": False, "data_ok": data_ok, "sources": results,
           "run_at": datetime.now(TZ).isoformat(timespec="seconds")}
    store.append_health(rec)
    try:
        store.put_health(rec)
    except Exception as e:
        print(f"[health] Firestore 失敗：{e}")
    missing = [k for k in SECRETS if not os.getenv(k)]
    summary(rec, hist + [rec], missing)
    bad = {k: v for k, v in results.items() if not v["ok"]}
    if bad:
        lines = [f"⚠️ 台股資料異常 {d:%Y-%m-%d}" + ("（今日不發建議）" if not data_ok else "")]
        lines += [f"・{BY_NAME[k].label}：{'；'.join(v['issues'])}" for k, v in bad.items()]
        telegram("\n".join(lines))
    elif ping:  # 手動測試：成功也發一則
        telegram(f"✅ 台股資料 {d:%Y-%m-%d} 全部正常（{len(results)} 個來源）")
    return 0 if data_ok else 1


def summary(rec: dict, hist: list[dict], missing: list[str]) -> None:
    out = [f"## 資料抓取 {rec['date']}", ""]
    if rec.get("holiday"):
        out.append("非交易日／尚未公布，未抓取。")
    else:
        out.append(f"data_ok：**{rec['data_ok']}**\n\n| 來源 | 結果 | 筆數 | 連續成功日 | 問題 |\n|---|---|---|---|---|")
        for k, v in rec["sources"].items():
            out.append(f"| {BY_NAME[k].label} | {'✅' if v['ok'] else '❌'} | {v['rows']} | "
                       f"{store.streak(hist, k)} | {'；'.join(v['issues'])} |")
    if missing:
        out.append(f"\n缺少 Secrets：{', '.join(missing)}（相關步驟已略過）")
    text = "\n".join(out)
    print(text)
    if p := os.getenv("GITHUB_STEP_SUMMARY"):
        with open(p, "a", encoding="utf-8") as f:
            f.write(text + "\n")


def backfill(start: date, end: date, names: list[str] | None) -> int:
    """回補歷史（只寫私人資料 repo，不寫 Firestore、不發提醒）。"""
    srcs = [BY_NAME[n] for n in names] if names else [s for s in SOURCES if s.history]
    hist, fails, d = store.load_health(), 0, start
    while d <= end:
        if d.weekday() < 5:
            ymd = d.strftime("%Y%m%d")
            for s in srcs:
                p = store.data_dir()
                if p and (p / "raw" / s.name / ymd[:4] / f"{ymd}.csv.gz").exists():
                    continue
                r = run_source(s, d, hist, to_fs=False, lagged=False)
                if not r["ok"] and "當日無資料" not in r["issues"][0]:
                    fails += 1
                print(f"{ymd} {s.name}: {r['rows']} {r['issues'] or ''}")
        d += timedelta(days=1)
    print(f"回補完成，失敗 {fails} 次")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date")
    ap.add_argument("--only", help="逗號分隔來源名稱")
    ap.add_argument("--ping", action="store_true", help="成功也發 Telegram（測試用）")
    ap.add_argument("--backfill", nargs=2, metavar=("START", "END"))
    ap.add_argument("--need-retry", action="store_true", help="19:30 補跑判斷：今日 data_ok=False（或未跑）才回 0")
    a = ap.parse_args(argv)
    if a.need_retry:
        ymd = datetime.now(TZ).strftime("%Y%m%d")
        rec = next((h for h in reversed(store.load_health()) if h["date"] == ymd), None)
        need = rec is None or (not rec.get("holiday") and not rec.get("data_ok"))
        print(f"{ymd} 需要補跑：{need}")
        return 0 if need else 1
    names = a.only.split(",") if a.only else None
    if a.backfill:
        s, e = (date.fromisoformat(x) for x in a.backfill)
        return backfill(s, e, names)
    today = datetime.now(TZ).date()
    if a.date == "prev":  # 前一個平日（CI 冒煙測試用）
        d = today - timedelta(days=1)
        while d.weekday() >= 5:
            d -= timedelta(days=1)
    else:
        d = date.fromisoformat(a.date) if a.date else today
    return daily(d, names, a.ping)


if __name__ == "__main__":
    sys.exit(main())
