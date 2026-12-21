"""盤中報價：證交所基本市況報導（MIS，約 5 秒更新）、期交所行情、Yahoo 美股（含盤前盤後）。"""
from __future__ import annotations

import time

from ..data.guard import to_num
from ..data.http import FetchError, get

MIS = "https://mis.twse.com.tw/stock/api/getStockInfo.jsp"
TAIFEX = "https://mis.taifex.com.tw/futures/api/getQuoteList"
YF = "https://query2.finance.yahoo.com/v8/finance/chart/{sym}"


def parse_mis(j: dict) -> dict[str, dict]:
    out = {}
    for m in j.get("msgArray") or []:
        last = to_num(m.get("z"))
        if last is None:  # 尚無成交：取最佳買價
            last = to_num((m.get("b") or "").split("_")[0])
        out[m.get("c")] = {"name": m.get("n"), "price": last, "prev": to_num(m.get("y")),
                           "open": to_num(m.get("o")), "high": to_num(m.get("h")), "low": to_num(m.get("l")),
                           "vol_lots": to_num(m.get("v")), "date": m.get("d"), "time": m.get("t")}
    return out


def mis(keys: list[str]) -> dict[str, dict]:
    """keys 例：tse_2330.tw、otc_6488.tw、tse_t00.tw（加權指數）。"""
    out = {}
    for i in range(0, len(keys), 40):
        out.update(parse_mis(_mis_json("|".join(keys[i:i + 40]))))
    return out


def _mis_json(ex_ch: str, tries: int = 3) -> dict:
    """MIS 偶爾回非 JSON（維護頁／限流）或斷線：退避重試，仍失敗才丟 FetchError。"""
    err = None
    for n in range(tries):
        try:
            return get(MIS, params={"ex_ch": ex_ch, "json": "1", "delay": "0"}).json()
        except (ValueError, FetchError) as e:  # JSONDecodeError 是 ValueError 子類
            err = e
            time.sleep(10 * (n + 1))
    raise FetchError(f"MIS 連續 {tries} 次失敗：{str(err)[:120]}")


def key(code: str, market: str) -> str:
    return f"{'otc' if market == '上櫃' else 'tse'}_{code}.tw"


def parse_taifex(j: dict) -> dict | None:
    rows = ((j.get("RtData") or {}).get("QuoteList")) or []
    for r in rows:  # 第一筆為近月（排除價差組合）
        if r.get("CID") == "TXF" and "/" not in str(r.get("SymbolID", "")):
            last, ref = to_num(r.get("CLastPrice")), to_num(r.get("CRefPrice"))
            if last and ref:
                return {"symbol": r.get("SymbolID"), "price": last, "ref": ref, "chg_pct": (last / ref - 1) * 100}
    return None


def taifex_tx() -> dict | None:
    import requests
    r = requests.post(TAIFEX, json={"MarketType": "0", "SymbolType": "F", "KindID": "1", "CID": "TXF",
                                    "ExpireMonth": "", "RowSize": "全部", "PageNo": "", "SortColumn": "",
                                    "AscDesc": "A"}, timeout=20, headers={"User-Agent": "Mozilla/5.0"})
    r.raise_for_status()
    return parse_taifex(r.json())


def parse_yahoo_last(j: dict) -> dict | None:
    res = ((j.get("chart") or {}).get("result") or [None])[0]
    if not res:
        return None
    meta = res["meta"]
    q = res["indicators"]["quote"][0]
    closes = [c for c in q.get("close") or [] if c is not None]
    vols = [v for v in q.get("volume") or [] if v is not None]
    prev = meta.get("chartPreviousClose") or meta.get("previousClose")
    last = closes[-1] if closes else meta.get("regularMarketPrice")
    if not last or not prev:
        return None
    return {"price": last, "prev": prev, "chg_pct": (last / prev - 1) * 100, "volume": sum(vols)}


def us(sym: str) -> dict | None:
    """最新價（含盤前／盤後延長時段）與前一交易日收盤比。"""
    j = get(YF.format(sym=sym), params={"range": "1d", "interval": "5m", "includePrePost": "true"}, retries=2).json()
    return parse_yahoo_last(j)
