"""A7 風險過濾：處置股、注意股、全額交割（變更交易／管理股票）一律排除；成交值門檻在私人 params/risk.json：
{"min_value20": 20日均成交金額下限（億）, "notice_days": 注意股排除天數（含公布日）}
來源為私人 repo raw/ 的每日公告；回測時依當日（含以前）已公布資料判斷，不偷看未來。"""
from __future__ import annotations
import re
from functools import lru_cache

from .. import history as H

ROC = re.compile(r"(\d{2,3})/(\d{1,2})/(\d{1,2})")


def _roc(s: str) -> list[str]:
    return [f"{int(y) + 1911:04d}{int(m):02d}{int(d):02d}" for y, m, d in ROC.findall(str(s))]


def _code(r: dict) -> str:
    for k in ("證券代號", "代號", "股票代號", "有價證券代號", "Code", "SecuritiesCompanyCode"):
        if r.get(k):
            return re.sub(r"[^0-9A-Z]", "", str(r[k]).split("(")[0].upper())
    return ""


def _period(r: dict) -> list[str]:
    for k, v in r.items():
        if "起" in k or "期間" in k:
            ds = _roc(v)
            if len(ds) >= 2:
                return ds[:2]
    return []


@lru_cache(maxsize=4096)
def excluded(ymd: str, notice_days: int = 1) -> dict[str, str]:
    """回傳 {代號: 原因}。"""
    out: dict[str, str] = {}
    # 處置：近 30 個公布日內公布、處置期間涵蓋 ymd
    for src in ("twse_punish", "tpex_disposal"):
        for d in H.dates(src, ymd)[-30:]:
            for r in H.load(src, d):
                per = _period(r)
                if per and per[0] <= ymd <= per[1]:
                    out[_code(r)] = "處置股"
    # 注意：公布日起 notice_days 個交易日
    for src in ("twse_notice", "tpex_attention"):
        for d in H.dates(src, ymd)[-max(1, notice_days):]:
            for r in H.load(src, d):
                out.setdefault(_code(r), "注意股")
    # 全額交割／管理股票：最新一期名單
    for src in ("twse_cmode", "tpex_cmode"):
        _, rows = H.latest(src, ymd)
        for r in rows:
            txt = " ".join(str(v) for v in r.values())
            if any(k in txt for k in ("全額", "變更交易", "管理股票")) or src == "twse_cmode":
                out[_code(r)] = "全額交割"
    out.pop("", None)
    return out


def cfg() -> dict:
    return H.params("risk") or {}
