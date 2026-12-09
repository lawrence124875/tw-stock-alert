"""C2 題材清單（私人 params/themes.json）：
{"themes": {"題材名": {"early": 是否早期題材, "core": [代號…], "edge": [代號…], "keywords": [業務關鍵字…]}}}
每檔標「主業／沾邊」，題材 early=true 時另標「早期題材」；一檔可屬於多個題材。"""
from __future__ import annotations
from functools import lru_cache

from .. import history as H


def load() -> dict:
    return (H.params("themes") or {}).get("themes", {})


@lru_cache(maxsize=1)
def _index(_key: str) -> dict[str, list[dict]]:
    m: dict[str, list[dict]] = {}
    for name, t in load().items():
        for role, codes in (("主業", t.get("core", [])), ("沾邊", t.get("edge", []))):
            for c in codes:
                m.setdefault(str(c), []).append({"theme": name, "role": role, "early": bool(t.get("early"))})
    return m


def tags(code: str) -> list[dict]:
    return _index(str(H.root())).get(code, [])


def names(code: str) -> list[str]:
    return [t["theme"] for t in tags(code)]
