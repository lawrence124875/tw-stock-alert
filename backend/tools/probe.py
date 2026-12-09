"""一次性端點探測（CI probe job 用）：列出 OpenAPI 相關路徑與候選端點欄位。"""
import json, re, sys
from datetime import date, timedelta
import requests
H = {"User-Agent": "Mozilla/5.0"}
KW = re.compile("處置|注意|全額|變更交易|融資|融券|借券|外資|除權|除息|法說|產業|基本資料|ETF|受益|分散|集保|折溢價|股權")

def sw(url):
    try:
        j = requests.get(url, headers=H, timeout=30).json()
        for p, v in j.get("paths", {}).items():
            s = " ".join(x.get("summary", "") for x in v.values() if isinstance(x, dict))
            if KW.search(s):
                print("SW", p, s)
    except Exception as e:
        print("SWERR", url, e)

def hit(url, **kw):
    try:
        m = "post" if "data" in kw else "get"
        r = getattr(requests, m)(url, headers=H, timeout=30, **kw)
        t = r.text
        try:
            j = r.json()
            if isinstance(j, list):
                print("OK", url, kw.get("params"), "list", len(j), list(j[0].keys()) if j else None, json.dumps(j[0], ensure_ascii=False)[:300] if j else "")
            else:
                ks = {k: (v if not isinstance(v, list) else f"list{len(v)}") for k, v in j.items() if k != "data"}
                print("OK", url, kw.get("params"), json.dumps(ks, ensure_ascii=False)[:600], json.dumps((j.get("data") or j.get("tables") or [None])[0], ensure_ascii=False)[:300])
        except Exception:
            r.encoding = r.apparent_encoding
            print("TXT", url, r.status_code, len(t), r.text[:400].replace("\n", " "))
    except Exception as e:
        print("ERR", url, e)

d = date.today() - timedelta(days=1)
while d.weekday() >= 5: d -= timedelta(days=1)
ds, dsl = f"{d:%Y%m%d}", f"{d:%Y/%m/%d}"
sw("https://openapi.twse.com.tw/v1/swagger.json")
sw("https://www.tpex.org.tw/openapi/swagger.json")
T = "https://www.twse.com.tw/rwd/zh/"
for path, p in [("announcement/punish", {"startDate": ds, "endDate": ds}), ("announcement/notice", {"startDate": ds, "endDate": ds}),
                ("marginTrading/MI_MARGN", {"date": ds, "selectType": "ALL"}), ("marginTrading/MI_MARGN", {"date": "20160105", "selectType": "ALL"}),
                ("fund/MI_QFIIS", {"date": "20160105", "selectType": "ALLBUT0999"}), ("announcement/punish", {"startDate": "20160101", "endDate": "20160131"})]:
    hit(T + path, params={**p, "response": "json"})
P = "https://www.tpex.org.tw/www/zh-tw/"
for path in ("margin/balance", "margin/sbl", "insti/qfii", "insti/qfiiStat", "bulletin/disposal", "bulletin/attention", "margin/sblDaily"):
    hit(P + path, params={"date": dsl, "response": "json"})
    hit(P + path, data={"date": dsl, "response": "json"})
hit("https://opendata.tdcc.com.tw/getOD.ashx?id=1-5")
hit("https://mis.twse.com.tw/stock/data/all_etf.txt")
hit("https://mopsov.twse.com.tw/mops/web/ajax_t100sb02_1", data={"encodeURIComponent": 1, "step": 1, "firstin": 1, "off": 1, "TYPEK": "sii", "year": d.year - 1911, "month": f"{d.month:02d}"})
hit("https://mopsov.twse.com.tw/mops/web/ajax_t05st03", data={"encodeURIComponent": 1, "step": 1, "firstin": 1, "off": 1, "queryName": "co_id", "inpuType": "co_id", "TYPEK": "all", "co_id": "2330"})
