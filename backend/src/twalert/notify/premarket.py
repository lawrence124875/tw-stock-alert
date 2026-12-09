"""盤前摘要（08:30 台北）：昨晚美股、以最新標普漲跌重算買進分數、今日名單、事件日曆。
python -m twalert.notify.premarket [--dry]"""
from __future__ import annotations
import argparse
import copy
import sys
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from .. import history as H
from ..data import store
from ..data.guard import to_num
from ..signals import sp500_filter
from .push import send

TZ = ZoneInfo("Asia/Taipei")
US = {"SP500": "標普 500", "^SOX": "費半", "NVDA": "輝達", "TSM": "台積電 ADR"}


def us_last_night(today: date) -> dict[str, dict]:
    from .. import yahoo
    out = {}
    for sym, lab in US.items():
        try:
            df = yahoo.daily(sym, today - timedelta(days=12), today + timedelta(days=1))
            df = df[df.index < today]
            if len(df) >= 2:
                out[sym] = {"label": lab, "date": str(df.index[-1]), "close": round(float(df["close"].iloc[-1]), 2),
                            "chg_pct": round(float(df["close"].iloc[-1] / df["close"].iloc[-2] - 1) * 100, 2)}
        except Exception as e:
            print(f"[us] {sym} {str(e)[:80]}")
    return out


def refilter(lst: dict, chg: float | None) -> dict:
    """以昨晚標普漲跌，從原始分數重新套用標普過濾。"""
    out = copy.deepcopy(lst)
    tiers = sp500_filter.load_tiers()
    for x in out["stocks"] + out["etfs"]:
        if "raw_score" in x:
            x["score"] = x.pop("raw_score")
        x.pop("sp500_ref", None)
        x["notes"] = [n for n in x.get("notes", []) if not n.startswith(sp500_filter.NOTE)]
    sp500_filter.apply(out["stocks"] + out["etfs"], chg, tiers)
    for k in ("stocks", "etfs"):
        out[k].sort(key=lambda x: -x["score"])
    out["sp500_chg"] = chg
    return out


def events(today: date) -> dict:
    ymd = today.strftime("%Y%m%d")
    ex = []
    _, rows = H.latest("twse_exright", ymd)
    for r in rows:
        s = str(r.get("除權除息日期", ""))  # 例：115年12月08日
        try:
            y, rest = s.split("年")
            m, d = rest.replace("日", "").split("月")
            dd = date(int(y) + 1911, int(m), int(d))
        except ValueError:
            continue
        if today <= dd <= today + timedelta(days=14):
            ex.append({"date": str(dd), "code": str(r.get("股票代號", "")).strip(), "name": str(r.get("名稱", "")).strip(),
                       "type": r.get("除權息"), "cash": to_num(r.get("現金股利"))})
    import re
    from ..signals.risk import _code
    _, rows = H.latest("tpex_exright", ymd)  # 上櫃除權息預告（欄名不固定：找日期格式欄位）
    for r in rows:
        for k, v in r.items():
            m = re.fullmatch(r"(\d{3})(\d{2})(\d{2})|(\d{2,3})/(\d{1,2})/(\d{1,2})", str(v).strip())
            if m and ("除" in k or "Date" in k):
                g = [x for x in m.groups() if x]
                dd = date(int(g[0]) + 1911, int(g[1]), int(g[2]))
                if today <= dd <= today + timedelta(days=14):
                    name = next((str(r[x]).strip() for x in r if "名稱" in x or "Name" in x), "")
                    ex.append({"date": str(dd), "code": _code(r), "name": name, "type": "除權息（上櫃）", "cash": None})
                break
    _, fomc = H.latest("fomc", ymd)
    nxt = sorted(r["日期"] for r in fomc if r.get("日期", "") >= str(today))[:3]
    _, conf = H.latest("mops_conf", ymd)
    cf = sorted([{"date": r["日期"], "code": r["代號"], "name": r["名稱"]} for r in conf
                 if str(today) <= r.get("日期", "") <= str(today + timedelta(days=14))], key=lambda x: x["date"])
    due = date(today.year, today.month, 10) if today.day <= 10 else \
        date(today.year + (today.month == 12), today.month % 12 + 1, 10)
    return {"exright": sorted(ex, key=lambda x: x["date"]), "fomc_next": nxt, "conf": cf[:200],
            "revenue_due": str(due)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry", action="store_true")
    a = ap.parse_args(argv)
    today = datetime.now(TZ).date()
    if today.weekday() >= 5:
        return 0
    lst = H.read_json("signals/short/latest.json")
    us = us_last_night(today)
    L = ["【昨晚美股】"] + [f"{v['label']} {v['close']:,}（{v['chg_pct']:+.2f}%）" for v in us.values()]
    out = None
    if lst and lst.get("data_ok", True) and lst.get("stocks") is not None:
        out = refilter(lst, (us.get("SP500") or {}).get("chg_pct"))
        L.append(f"【今日觀察名單】（{lst['date']} 盤後產出）")
        L += [f"{x['code']} {x['name']} {x['score']:.0f} 分" for x in out["stocks"][:5]]
        L += [f"{x['code']} {x['name']} {x['score']:.0f} 分" for x in out["etfs"][:5]]
        if any(x.get("sp500_ref") for x in out["stocks"] + out["etfs"]):
            L.append("⚠️ 標普 500 參考：昨晚美股大跌，買進分數已打折")
    else:
        L.append("今日無名單（資料異常或尚未產出）")
    ev = events(today)
    held = {x["code"] for x in (out or {}).get("stocks", []) + (out or {}).get("etfs", [])}
    ex_today = [e for e in ev["exright"] if e["date"] == str(today)]
    if ex_today:
        L.append("【今日除權息】" + "、".join(f"{e['code']}{e['name']}" + ("★" if e["code"] in held else "") for e in ex_today[:10]))
    cf = [e for e in ev.get("conf", []) if e["date"] == str(today) and e["code"] in held]
    if cf:
        L.append("【今日法說會】" + "、".join(f"{e['code']}{e['name']}" for e in cf))
    if ev.get("revenue_due") and 0 <= (date.fromisoformat(ev["revenue_due"]) - today).days <= 2:
        L.append(f"【月營收】{ev['revenue_due']} 前公布，留意名單個股營收年增")
    if ev["fomc_next"] and ev["fomc_next"][0] <= str(today + timedelta(days=2)):
        L.append(f"【FOMC】{ev['fomc_next'][0]} 公布利率決議，留意波動")
    if a.dry:
        print("\n".join(L))
        return 0
    db = store.firestore()
    if db is not None:
        if out:
            db.collection(store.col("lists")).document("short").set(out)
        db.collection(store.col("meta")).document("events").set({**ev, "us": us, "updated": str(today)})
    if out:
        H.write_json("signals/short/latest.json", out)
    send("premarket", f"🌅 盤前摘要 {today}", L)
    return 0


if __name__ == "__main__":
    sys.exit(main())
