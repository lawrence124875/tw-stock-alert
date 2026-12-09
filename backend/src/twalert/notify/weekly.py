"""C6 每週週報（週六）：三個虛擬帳戶本週變化、上線門檻進度、訊號事後追蹤、題材熱度、策略健康度。
python -m twalert.notify.weekly [--dry]"""
from __future__ import annotations
import argparse
import sys

from .. import history as H
from ..accounts.run import ACCOUNTS
from .push import send


def lines() -> list[str]:
    L = []
    for k, lab in ACCOUNTS.items():
        st = H.read_json(f"paper/accounts/{k}.json")
        if not st:
            continue
        cur = st["sim"]["curve"]
        if not cur:
            continue
        w = cur[-6]["equity"] if len(cur) > 5 else st["sim"]["capital"]
        chg = (cur[-1]["equity"] / w - 1) * 100
        ck = (st.get("checklist") or {}).get("sim→small") or []
        prog = f"｜上線門檻 {sum(1 for x in ck if x[1])}/{len(ck)}" if ck else ""
        L.append(f"{lab}（{st['stage']}）淨值 {cur[-1]['equity']:,.0f}｜本週 {chg:+.2f}%{prog}")
    tr = H.read_json("signals/track.json") or {}
    from ..accounts.track import summary
    s = summary(tr.get("items", []))
    L.append("【訊號事後追蹤】" + "；".join(f"{h} 日 勝率 {s[f'd{h}']['win_rate']}% 平均 {s[f'd{h}']['avg']}%（{s[f'd{h}']['n']} 筆）"
                                    for h in (5, 20, 60) if s[f"d{h}"]["n"]) if s["n"] else "【訊號事後追蹤】尚無資料")
    th = (H.read_json("signals/themes/latest.json") or {}).get("themes", [])
    if th:
        L.append("【題材熱度】" + "、".join(f"{t['theme']} {t['flow5']:+.1f} 億" + ("↑" if t["accel"] > 0 else "↓") for t in th[:3]))
    h = H.read_json("backtest/health.json") or {}
    if h:
        L.append(f"【策略健康度】{'🔴 需注意' if h.get('alert') else '🟢 正常'}")
    return L


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry", action="store_true")
    a = ap.parse_args(argv)
    L = lines()
    if a.dry:
        print("週報產生完成（--dry 不推送）")
        return 0
    send("strategy", "📅 每週週報", L or ["本週無資料"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
