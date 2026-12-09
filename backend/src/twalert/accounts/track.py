"""A4 訊號事後追蹤：每則短線通知（盤中＋盤後高分）記錄通知價，之後自動補上 5／20／60 個交易日後的報酬（未扣成本）。
存私人 repo signals/track.json。"""
from __future__ import annotations
from functools import lru_cache

from .. import history as H
from ..signals import panel as P

HORIZONS = (5, 20, 60)
PATH = "signals/track.json"


@lru_cache(maxsize=256)
def closes_on(ymd: str) -> dict[str, float]:
    out = {}
    for r in H.load("twse_price", ymd):
        if (v := P._first(r, "收盤價")) is not None:
            out[P.code_of(r)] = v
    for r in H.load("tpex_price", ymd):
        if (v := P._first(r, "收盤")) is not None:
            out[P.code_of(r)] = v
    return out


def add(items: list[dict]) -> None:
    st = H.read_json(PATH) or {"items": []}
    seen = {(x["d"], x["code"]) for x in st["items"]}
    for x in items:
        if (x["d"], x["code"]) not in seen and x.get("price"):
            st["items"].append({k: x.get(k) for k in ("d", "code", "name", "price", "src", "score")})
            seen.add((x["d"], x["code"]))
    H.write_json(PATH, st)


def update(today: str) -> dict:
    st = H.read_json(PATH) or {"items": []}
    ds = H.dates("twse_price", today)
    pos = {d: i for i, d in enumerate(ds)}
    for x in st["items"]:
        i = pos.get(x["d"])
        if i is None:
            continue
        for h in HORIZONS:
            k = f"r{h}"
            if x.get(k) is None and i + h < len(ds):
                c = closes_on(ds[i + h]).get(x["code"])
                if c:
                    x[k] = round((c / x["price"] - 1) * 100, 2)
    H.write_json(PATH, st)
    return summary(st["items"])


def summary(items: list[dict]) -> dict:
    out = {"n": len(items), "recent": items[-30:][::-1]}
    for h in HORIZONS:
        xs = [x[f"r{h}"] for x in items if x.get(f"r{h}") is not None]
        out[f"d{h}"] = {"n": len(xs), "win_rate": round(sum(v > 0 for v in xs) / len(xs) * 100, 1) if xs else None,
                        "avg": round(sum(xs) / len(xs), 2) if xs else None}
    return out
