"""讀私人資料 repo 的原始檔（raw/<來源>/<年>/<日期>.csv.gz）。"""
from __future__ import annotations
import csv
import gzip
import io
import json
import os
from pathlib import Path


def root() -> Path:
    return Path(os.getenv("DATA_DIR", "data"))


def dates(source: str, upto: str | None = None) -> list[str]:
    d = root() / "raw" / source
    out = sorted(p.name[:8] for p in d.glob("*/*.csv.gz")) if d.is_dir() else []
    return [x for x in out if upto is None or x <= upto]


def load(source: str, ymd: str) -> list[dict]:
    p = root() / "raw" / source / ymd[:4] / f"{ymd}.csv.gz"
    if not p.exists():
        return []
    return list(csv.DictReader(io.StringIO(gzip.decompress(p.read_bytes()).decode("utf-8"))))


def latest(source: str, upto: str) -> tuple[str | None, list[dict]]:
    ds = dates(source, upto)
    return (ds[-1], load(source, ds[-1])) if ds else (None, [])


def params(name: str) -> dict | None:
    """策略參數只放私人 repo params/<name>.json；公開程式不含任何數值。"""
    p = root() / "params" / f"{name}.json"
    return json.loads(p.read_text("utf-8")) if p.is_file() else None


def write_json(rel: str, obj) -> Path:
    p = root() / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=1, default=str), "utf-8")
    return p


def read_json(rel: str):
    p = root() / rel
    return json.loads(p.read_text("utf-8")) if p.is_file() else None
