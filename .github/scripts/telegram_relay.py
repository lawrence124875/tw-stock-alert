#!/usr/bin/env python3
"""解密 PAYLOAD（X25519 + AES-GCM）後用 TELEGRAM_BOT_TOKEN 送到 TELEGRAM_CHAT_ID。MODE=pubkey 只印公鑰。
PLAIN_FILE 有值時直接送該檔內容（本 repo 自己產生的公開資料用，例如匯率）。日誌不印內容。"""
import os, sys, json, zlib, base64, hashlib, urllib.request, urllib.parse
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
t = os.environ.get('T', ''); c = os.environ.get('C', '')
if not t or not c:
    print('::error::缺少 TELEGRAM_BOT_TOKEN 或 TELEGRAM_CHAT_ID'); sys.exit(1)
priv = X25519PrivateKey.from_private_bytes(hashlib.sha256(b'lclab-relay-v1|' + t.encode()).digest())
if os.environ.get('MODE') == 'pubkey':
    pub = priv.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    print('RELAY_PUBKEY=' + base64.b64encode(pub).decode()); sys.exit(0)
try:
  if os.environ.get('PLAIN_FILE'):
    msg = open(os.environ['PLAIN_FILE'], encoding='utf-8').read()
  else:
    raw = base64.b64decode(os.environ.get('PAYLOAD', ''))
    eph = X25519PublicKey.from_public_bytes(raw[:32])
    key = HKDF(hashes.SHA256(), 32, None, b'lclab-telegram-relay-v1').derive(priv.exchange(eph))
    msg = zlib.decompress(AESGCM(key).decrypt(raw[32:44], raw[44:], None)).decode('utf-8')
except Exception as e:
    print(f'::error::內容無法解密：{type(e).__name__}'); sys.exit(1)
msg = msg.replace('**', '').strip()
if not msg:
    print('::error::沒有內容可傳'); sys.exit(1)
parts, cur = [], ''
for para in msg.split('\n\n'):
    add = ('\n\n' if cur else '') + para
    if cur and len(cur) + len(add) > 3900:
        parts.append(cur); cur = para
    else:
        cur += add
if cur:
    parts.append(cur)
out = []
for p in parts:
    while len(p) > 4000:
        out.append(p[:4000]); p = p[4000:]
    out.append(p)
for p in out:
    q = {'chat_id': c, 'text': p, 'disable_web_page_preview': 'true'}
    if os.environ.get('SILENT'):
        q['disable_notification'] = 'true'
    data = urllib.parse.urlencode(q).encode()
    try:
        with urllib.request.urlopen('https://api.telegram.org/bot' + t + '/sendMessage', data, timeout=30) as r:
            ok = json.load(r).get('ok')
    except urllib.error.HTTPError as e:
        print(f'::error::Telegram 回傳 HTTP {e.code}'); sys.exit(1)
    except Exception as e:
        print(f'::error::連線失敗：{type(e).__name__}'); sys.exit(1)
    if not ok:
        print('::error::Telegram 回傳 ok=false'); sys.exit(1)
print(f'已送出 {len(out)} 則')
