"""儲存：私人資料 repo（完整原始檔＋健康紀錄）與 Firestore（App 讀取）。"""
from __future__ import annotations
import csv
import gzip
import io
import json
import os
from pathlib import Path

CHUNK = 400  # Firestore 單文件 1MB 上限，分塊寫入
# Firebase 專案與其他 App 共用：所有 collection 加前綴，避免撞名
PREFIX = os.getenv("FS_PREFIX", "twsa_")


def col(name: str) -> str:
    return PREFIX + name


# ---------- 私人資料 repo（DATA_DIR = tw-stock-data checkout） ----------
def data_dir() -> Path | None:
    p = os.getenv("DATA_DIR")
    return Path(p) if p and Path(p).is_dir() else None


def archive(source: str, ymd: str, rows: list[dict]) -> Path | None:
    root = data_dir()
    if root is None or not rows:
        return None
    path = root / "raw" / source / ymd[:4] / f"{ymd}.csv.gz"
    path.parent.mkdir(parents=True, exist_ok=True)
    cols = list(dict.fromkeys(k for r in rows for k in r))
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=cols)
    w.writeheader()
    w.writerows(rows)
    path.write_bytes(gzip.compress(buf.getvalue().encode("utf-8"), mtime=0))
    return path


def _health_path() -> Path | None:
    root = data_dir()
    return root / "raw" / "_health" / "history.jsonl" if root else None


def load_health() -> list[dict]:
    p = _health_path()
    if not p or not p.exists():
        return []
    return [json.loads(x) for x in p.read_text().splitlines() if x.strip()]


def append_health(rec: dict) -> None:
    p = _health_path()
    if not p:
        return
    hist = [h for h in load_health() if h["date"] != rec["date"]] + [rec]
    hist.sort(key=lambda h: h["date"])
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("".join(json.dumps(h, ensure_ascii=False) + "\n" for h in hist))


def prev_rows(hist: list[dict], source: str, before: str) -> int | None:
    for h in reversed(hist):
        if h["date"] < before and (s := h["sources"].get(source)) and s.get("ok") and s.get("rows"):
            return s["rows"]
    return None


def streak(hist: list[dict], source: str) -> int:
    """最近連續成功的交易日數（假日紀錄不計）。"""
    n = 0
    for h in reversed(hist):
        if h.get("holiday"):
            continue
        s = h["sources"].get(source)
        if not s or not s.get("ok"):
            break
        n += 1
    return n


# ---------- Firestore ----------
_db = None


def firestore():
    global _db
    if _db is not None:
        return _db
    sa = os.getenv("FIREBASE_SERVICE_ACCOUNT")
    if not sa:
        return None
    import firebase_admin
    from firebase_admin import credentials, firestore as fs
    if not firebase_admin._apps:
        firebase_admin.initialize_app(credentials.Certificate(json.loads(sa)))
    _db = fs.client()
    return _db


def put_rows(ymd: str, source: str, rows: list[dict]) -> int:
    """原始資料預設不進 Firestore（省共用免費額度，原始檔在私人 repo）；FS_RAW=1 才寫。"""
    db = firestore()
    if db is None or os.getenv("FS_RAW") != "1":
        return 0
    c = db.collection(col("daily")).document(ymd).collection(source)
    n = 0
    for i in range(0, len(rows), CHUNK):
        c.document(f"{i // CHUNK:03d}").set({"rows": rows[i:i + CHUNK]})
        n += 1
    return n


def put_health(rec: dict) -> bool:
    db = firestore()
    if db is None:
        return False
    db.collection(col("health")).document(rec["date"]).set(rec)
    db.collection(col("meta")).document("latest").set(
        {"date": rec["date"], "data_ok": rec["data_ok"], "run_at": rec["run_at"]})
    return True
