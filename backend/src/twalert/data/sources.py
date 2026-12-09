"""各資料來源抓取器。每個 fetch(d) 回傳 list[dict]；回傳 None 代表該日無資料（假日/尚未公布）。
端點皆為官方免費公開資料，不需帳號。"""
from __future__ import annotations
import csv
import io
import re
from dataclasses import dataclass
from datetime import date
from typing import Callable

from .guard import Rule
from .http import get

NO_DATA = ("沒有符合條件", "查詢無資料", "查無資料")


@dataclass
class Source:
    name: str
    label: str
    fetch: Callable[[date], list[dict] | None]
    rule: Rule
    critical: bool = True      # 關鍵來源異常 → 當日 data_ok=False，不發建議
    history: bool = False      # 可回補歷史
    lag: bool = False          # 晚間才公布：當日未出則取最近一個已公布交易日


def roc(d: date) -> str:
    return f"{d.year - 1911}/{d:%m/%d}"


def rows_from(fields: list[str], data: list[list]) -> list[dict]:
    return [dict(zip(fields, r)) for r in data]


def twse_json(j: dict, title_kw: str | None = None) -> list[dict] | None:
    """解析證交所 rwd JSON（fields/data 或 tables[]）。"""
    stat = str(j.get("stat", ""))
    if any(k in stat for k in NO_DATA):
        return None
    if "tables" in j:
        for t in j["tables"]:
            if not t.get("fields"):
                continue
            if title_kw is None or title_kw in (t.get("title") or ""):
                return rows_from(t["fields"], t.get("data") or [])
        return None if title_kw else []
    if stat.upper() != "OK":
        raise ValueError(f"stat={stat}")
    return rows_from(j.get("fields") or [], j.get("data") or [])


def _twse(path: str, d: date, title_kw=None, **params):
    p = {"date": f"{d:%Y%m%d}", "response": "json", **params}
    return twse_json(get(f"https://www.twse.com.tw/rwd/zh/{path}", params=p).json(), title_kw)


def _tpex(path: str, d: date, **params):
    p = {"date": f"{d:%Y/%m/%d}", "response": "json", **params}
    return twse_json(get(f"https://www.tpex.org.tw/www/zh-tw/{path}", params=p).json())


def _openapi(url: str, _d: date):
    j = get(url).json()
    return j if isinstance(j, list) else None


# ---------- 盤後每日 ----------
def twse_insti(d):  # 三大法人買賣超（上市）
    return _twse("fund/T86", d, selectType="ALLBUT0999")


def tpex_insti(d):  # 三大法人買賣超（上櫃）
    return _tpex("insti/dailyTrade", d, type="Daily", sect="EW")


def twse_price(d):  # 上市每日收盤行情（歷史股價）
    return _twse("afterTrading/MI_INDEX", d, title_kw="每日收盤行情", type="ALLBUT0999")


def tpex_price(d):  # 上櫃每日收盤行情
    return _tpex("afterTrading/dailyQuotes", d)


def twse_foreign_hold(d):  # 外資持股比率（上市）
    return _twse("fund/MI_QFIIS", d, selectType="ALLBUT0999")


def twse_valuation(d):  # 上市個股本益比、殖利率、股價淨值比（長線估值百分位）
    return _twse("afterTrading/BWIBBU_d", d, selectType="ALL")


def tpex_valuation(d):  # 上櫃個股本益比、殖利率、股價淨值比
    return _tpex("afterTrading/peQryDate", d)


def twse_sbl(d):  # 融券借券賣出餘額（上市）
    return _twse("marginTrading/TWT93U", d)


def parse_taifex_csv(text: str) -> list[dict] | None:
    rows = list(csv.reader(io.StringIO(text.strip())))
    if len(rows) < 2 or "日期" not in rows[0][0]:
        return None
    head = [h.strip() for h in rows[0]]
    return [dict(zip(head, [c.strip() for c in r])) for r in rows[1:] if r]


def taifex_fut_insti(d):  # 台指期三大法人（含外資未平倉）
    s = d.strftime("%Y/%m/%d")
    r = get("https://www.taifex.com.tw/cht/3/futContractsDateDown",
            data={"queryStartDate": s, "queryEndDate": s, "commodityId": "TXF"}, encoding="big5")
    return parse_taifex_csv(r.text)


def parse_taifex_fx(text: str, d: date) -> list[dict] | None:
    """期交所每日匯率 CSV：取指定日期那一列（尚未公布回 None）。"""
    rows = list(csv.reader(io.StringIO(text.strip())))
    if len(rows) < 2 or "日期" not in rows[0][0]:
        return None
    head = [h.strip() for h in rows[0]]
    want = d.strftime("%Y/%m/%d")
    out = [dict(zip(head, [c.strip() for c in r])) for r in rows[1:] if r and r[0].strip() == want]
    return out or None


def fx_taifex(d):  # 期交所每日匯率（台銀網站有機器人驗證，改用期交所）
    s = d.strftime("%Y/%m/%d")
    r = get("https://www.taifex.com.tw/cht/3/dailyFXRateDown",
            data={"queryStartDate": s, "queryEndDate": s}, encoding="big5")
    return parse_taifex_fx(r.text, d)


# ---------- 月／季／事件（OpenAPI 取最新一期） ----------
OA_TWSE = "https://openapi.twse.com.tw/v1/opendata/"
OA_TPEX = "https://www.tpex.org.tw/openapi/v1/"


def twse_revenue(d):  # 上市月營收
    return _openapi(OA_TWSE + "t187ap05_L", d)


def tpex_revenue(d):  # 上櫃月營收
    return _openapi(OA_TPEX + "mopsfin_t187ap05_O", d)


def twse_eps(d):  # 上市每季 EPS／損益
    return _openapi(OA_TWSE + "t187ap14_L", d)


def twse_dividend(d):  # 上市股利分派
    return _openapi(OA_TWSE + "t187ap45_L", d)


def twse_exright(d):  # 除權息預告（事件日曆）
    j = get("https://www.twse.com.tw/rwd/zh/exRight/TWT48U", params={"response": "json"}).json()
    return twse_json(j) or []


MONTHS = {m: i for i, m in enumerate(
    ["January", "February", "March", "April", "May", "June", "July", "August",
     "September", "October", "November", "December"], 1)}


def parse_fomc(html: str) -> list[dict]:
    out = []
    parts = re.split(r"(\d{4}) FOMC Meetings", html)
    for i in range(1, len(parts) - 1, 2):
        year = int(parts[i])
        for m, days in re.findall(r"fomc-meeting__month[^>]*>\s*<strong>([A-Za-z/]+)</strong>.*?"
                                  r"fomc-meeting__date[^>]*>([\d\-]+)", parts[i + 1], re.S):
            mon = MONTHS.get(m.split("/")[-1])
            last = days.split("-")[-1]
            if mon and last.isdigit():
                out.append({"事件": "FOMC", "日期": f"{year}-{mon:02d}-{int(last):02d}"})
    return out


def fomc(d):  # FOMC 會議日（取決議日）
    return parse_fomc(get("https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm").text)


def sp500(d):  # 標普 500 前一晚收盤（美股日期 < 台灣日期 d），供大盤風險過濾
    from ..yahoo import daily
    df = daily("SP500", date.fromordinal(d.toordinal() - 20), d)
    df = df[df.index < d]
    if len(df) < 2:
        return None
    chg = df["close"].pct_change() * 100
    return [{"日期": i.isoformat(), "收盤": round(c, 2), "漲跌幅": round(x, 3)}
            for i, c, x in zip(df.index[-5:], df["close"][-5:], chg[-5:])]


SOURCES: list[Source] = [
    Source("twse_insti", "三大法人(上市)", twse_insti, Rule(800, ("證券代號",)), history=True),
    Source("tpex_insti", "三大法人(上櫃)", tpex_insti, Rule(500), history=True),
    Source("twse_price", "收盤行情(上市)", twse_price, Rule(800, ("證券代號",)), history=True),
    Source("tpex_price", "收盤行情(上櫃)", tpex_price, Rule(500), history=True),
    Source("taifex_fut_insti", "台指期法人", taifex_fut_insti, Rule(3, ("身份別",)), history=True),
    Source("fx", "匯率(期交所)", fx_taifex, Rule(1, max_row_change=0), history=True),
    Source("twse_foreign_hold", "外資持股(上市)", twse_foreign_hold,
           Rule(800, ("證券代號",), {"全體外資及陸資持股比率": (0, 100)}), critical=False, lag=True),
    Source("twse_valuation", "本益比/殖利率(上市)", twse_valuation, Rule(800), critical=False),
    Source("tpex_valuation", "本益比/殖利率(上櫃)", tpex_valuation, Rule(400), critical=False),
    Source("twse_sbl", "借券賣出(上市)", twse_sbl, Rule(500), critical=False, lag=True),
    Source("twse_revenue", "月營收(上市)", twse_revenue, Rule(800, ("公司代號",), max_row_change=0.3), critical=False),
    Source("tpex_revenue", "月營收(上櫃)", tpex_revenue, Rule(500, max_row_change=0.3), critical=False),
    Source("twse_eps", "EPS(上市)", twse_eps, Rule(800, ("公司代號",), max_row_change=0.3), critical=False),
    Source("twse_dividend", "股利(上市)", twse_dividend, Rule(1, max_row_change=0), critical=False),
    Source("twse_exright", "除權息預告", twse_exright, Rule(0, max_row_change=0), critical=False),
    Source("sp500", "標普 500", sp500, Rule(2, ("日期",), {"漲跌幅": (-25, 25)}, max_row_change=0), critical=False),
    Source("fomc", "FOMC 日程", fomc, Rule(4, max_row_change=0), critical=False),
]
# 待查來源（下一串補）：ETF 受益權單位數、ETF 費用率/規模、ETF 成分股與 MSCI 調整、法說會、上櫃借券/外資持股。
BY_NAME = {s.name: s for s in SOURCES}
