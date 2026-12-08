"""Telegram 提醒；未設 Secret 時只印出，不中斷。"""
from __future__ import annotations
import os
import requests


def telegram(text: str) -> bool:
    tok, chat = os.getenv("TELEGRAM_BOT_TOKEN"), os.getenv("TELEGRAM_CHAT_ID")
    if not tok or not chat:
        print("[notify] 未設 TELEGRAM_*，略過：\n" + text)
        return False
    r = requests.post(f"https://api.telegram.org/bot{tok}/sendMessage",
                      data={"chat_id": chat, "text": text[:4000]}, timeout=20)
    ok = r.ok
    print(f"[notify] telegram {'ok' if ok else r.status_code}")
    return ok
