"""C2 題材清單核對（上線前＋每季）：
・check：抓公開資訊觀測站「主要經營業務」，題材成員的業務文字不含該題材任何關鍵字 → 列為「有疑問」給使用者確認
・suggest：掃全部上市櫃公司業務文字，含關鍵字但不在題材內 → 建議新成員（使用者確認後才加入 params/themes.json）
結果寫私人 repo themes/check.md、themes/suggest.md，並 Telegram 摘要。
python -m twalert.signals.themes_check check|suggest"""
from __future__ import annotations
import re
import sys

from .. import history as H
from ..data.http import get
from ..notify.push import send
from . import panel as P
from . import themes as T

URL = "https://mopsov.twse.com.tw/mops/web/ajax_t05st03"


def parse_business(html: str) -> str:
    m = re.search(r"主要經營業務.*?<td[^>]*>(.*?)</td>", html, re.S)
    return re.sub(r"<[^>]+>|&nbsp;|\s+", " ", m.group(1)).strip() if m else ""


def business(code: str) -> str:
    try:
        r = get(URL, data={"encodeURIComponent": 1, "step": 1, "firstin": 1, "off": 1, "queryName": "co_id",
                           "inpuType": "co_id", "TYPEK": "all", "co_id": code})
        r.encoding = "utf-8"
        return parse_business(r.text)
    except Exception as e:  # noqa: BLE001
        print(f"{code} 失敗：{str(e)[:80]}")
        return ""


def cache() -> dict:
    return H.read_json("themes/business.json") or {}


def check() -> list[dict]:
    th, biz = T.load(), cache()
    out = []
    for name, t in th.items():
        kws = t.get("keywords", [])
        for role, codes in (("主業", t.get("core", [])), ("沾邊", t.get("edge", []))):
            for c in map(str, codes):
                if c not in biz:
                    biz[c] = business(c)
                txt = biz[c]
                hit = [k for k in kws if k.lower() in txt.lower()]
                if not hit:
                    out.append({"theme": name, "code": c, "role": role, "business": txt[:120] or "（查無業務資料）"})
    H.write_json("themes/business.json", biz)
    L = ["# 題材成員核對（主要業務不含題材關鍵字者，請確認）", "", "| 題材 | 代號 | 標記 | 主要業務（節錄） |", "|---|---|---|---|"]
    L += [f"| {x['theme']} | {x['code']} | {x['role']} | {x['business']} |" for x in out]
    (H.root() / "themes").mkdir(exist_ok=True)
    (H.root() / "themes" / "check.md").write_text("\n".join(L) + "\n", "utf-8")
    send("strategy", "🧩 題材清單核對", [f"有疑問 {len(out)} 檔（業務文字不含關鍵字），明細在私人 repo themes/check.md"] +
         [f"・{x['theme']}｜{x['code']}（{x['role']}）" for x in out[:15]])
    return out


def suggest() -> list[dict]:
    th, biz = T.load(), cache()
    ymd = H.dates("twse_price")[-1]
    codes = [c for c in P.day_rows(ymd) if P.is_stock(c)]
    for c in codes:
        if c not in biz:
            biz[c] = business(c)
    H.write_json("themes/business.json", biz)
    names = {c: r.get("name", "") for c, r in P.day_rows(ymd).items()}
    out = []
    for name, t in th.items():
        have = set(map(str, t.get("core", []))) | set(map(str, t.get("edge", [])))
        for c in codes:
            if c in have:
                continue
            hit = [k for k in t.get("keywords", []) if k.lower() in (biz.get(c) or "").lower()]
            if hit:
                out.append({"theme": name, "code": c, "name": names.get(c, ""), "keywords": hit})
    L = ["# 題材新成員建議（每季；確認後手動加入 params/themes.json）", "", "| 題材 | 代號 | 名稱 | 命中關鍵字 |", "|---|---|---|---|"]
    L += [f"| {x['theme']} | {x['code']} | {x['name']} | {'、'.join(x['keywords'])} |" for x in out]
    (H.root() / "themes").mkdir(exist_ok=True)
    (H.root() / "themes" / "suggest.md").write_text("\n".join(L) + "\n", "utf-8")
    send("strategy", "🧩 題材新成員建議", [f"共 {len(out)} 檔候選，請到私人 repo themes/suggest.md 確認後再加入"])
    return out


def main(argv=None) -> int:
    cmd = (argv or sys.argv[1:] or ["check"])[0]
    r = {"check": check, "suggest": suggest}[cmd]()
    print(f"{cmd}：{len(r)} 筆（明細在私人 repo themes/）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
