"""模組6：通知出口。Telegram（主要，iPhone 也收得到）＋ Android FCM（topic）＋ Firestore 通知紀錄（App「通知紀錄」頁）。"""
from __future__ import annotations
from datetime import datetime
from zoneinfo import ZoneInfo

from ..data import store
from ..data.notify import telegram

TOPIC = "twsa"
KINDS = {"intraday": "盤中", "premarket": "盤前", "postmarket": "盤後", "alert": "提醒", "strategy": "策略"}


def send(kind: str, title: str, lines: list[str], data: dict | None = None, tg: bool = True) -> dict:
    """tg=False：C6 分級，非高分訊號只記錄在 App 通知紀錄，不推 Telegram／FCM。"""
    body = "\n".join(lines)
    res = {"telegram": telegram(f"{title}\n{body}") if tg else False, "fcm": False, "log": False}
    db = store.firestore()
    if db is None:
        return res
    now = datetime.now(ZoneInfo("Asia/Taipei"))
    try:
        db.collection(store.col("notifications")).add(
            {"kind": kind, "kind_label": KINDS.get(kind, kind), "title": title, "body": body,
             "data": data or {}, "ts": now.isoformat(timespec="seconds")})
        res["log"] = True
    except Exception as e:
        print(f"[notify] 紀錄失敗：{e}")
    if not tg:
        return res
    try:
        from firebase_admin import messaging
        messaging.send(messaging.Message(
            topic=TOPIC, notification=messaging.Notification(title=title, body=body[:300]),
            data={"kind": kind}, android=messaging.AndroidConfig(priority="high")))
        res["fcm"] = True
    except Exception as e:
        print(f"[notify] FCM 失敗：{str(e)[:200]}")
    print(f"[notify] {kind}: {res}")
    return res
