"""因子回測用的精簡歷史面板（寫入私人 repo factor/panel/）。
・daily_<年>.parquet：每日全部上市櫃證券（含之後下市者 → 無存活者偏差）
  欄位 date, code, mkt, close, ret（以官方漲跌價差回推參考價，已含除權息調整）, value, fnet, tnet, fhold
・revenue_<年>.parquet：MOPS 月營收（ym, code, rev, rev_ly）
・fin_<年>.parquet：MOPS 季報彙總（year, season, code, ni_ytd, equity）
python -m twalert.factor.fetch daily --year 2016 [--start 2016-01-01 --end 2016-12-31]
python -m twalert.factor.fetch revenue --year 2016
python -m twalert.factor.fetch fin --year 2016
python -m twalert.factor.fetch exright --year 2016
・exright_<年>.parquet：除權息計算結果（date, code, ref 除權息參考價）。官方「漲跌價差」在除息日是對前日收盤，
  不含配息；面板以 收盤／除權息參考價 改算當日報酬，報酬才含股利（總報酬）。
日誌只印筆數與缺漏，不印任何績效。"""
from __future__ import annotations
import argparse
import io
import re
import sys
import time
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from ..data import http
from ..data.sources import _tpex, _twse, twse_json

MOPS = "https://mopsov.twse.com.tw"
NUM = re.compile(r"[^\d.\-]")


def num(x) -> float:
    if x is None:
        return np.nan
    s = NUM.sub("", str(x))
    try:
        return float(s) if s not in ("", "-", ".", "-.") else np.nan
    except ValueError:
        return np.nan


def pick(fields: list[str], *must: str, any_of: tuple[str, ...] = (), exclude: tuple[str, ...] = ()) -> str | None:
    for f in fields:
        if all(m in f for m in must) and (not any_of or any(a in f for a in any_of)) \
                and not any(e in f for e in exclude):
            return f
    return None


# ---------- 每日 ----------
def twse_sign(s: str) -> float:
    s = str(s)
    if "+" in s:
        return 1.0
    if "-" in s:
        return -1.0
    if "X" in s.upper():
        return np.nan  # 不比價
    return 0.0


def _rows(tables) -> list[dict]:
    return tables or []


def parse_twse_price(rows: list[dict]) -> pd.DataFrame:
    out = []
    for r in rows:
        c = str(r.get("證券代號", "")).strip()
        close = num(r.get("收盤價"))
        sg = twse_sign(r.get("漲跌(+/-)", ""))
        chg = num(r.get("漲跌價差"))
        ref = close - sg * chg if not np.isnan(close) and not np.isnan(sg) and not np.isnan(chg) else np.nan
        out.append((c, close, close / ref - 1 if ref and ref > 0 else np.nan, num(r.get("成交金額"))))
    return pd.DataFrame(out, columns=["code", "close", "ret", "value"])


def tpex_price_rows(d: date) -> list[dict]:
    """上櫃行情含「管理股票」表（全額交割股），一併納入。"""
    p = {"date": f"{d:%Y/%m/%d}", "response": "json"}
    j = http.get("https://www.tpex.org.tw/www/zh-tw/afterTrading/dailyQuotes", params=p).json()
    rows = []
    for t in j.get("tables") or []:
        f = t.get("fields") or []
        rows += [dict(zip(f, x)) for x in t.get("data") or []]
    return rows


def parse_tpex_price(rows: list[dict]) -> pd.DataFrame:
    out = []
    for r in rows:
        c = str(r.get("代號", "")).strip()
        close = num(r.get("收盤"))
        chg = num(r.get("漲跌"))
        ref = close - chg if not np.isnan(close) and not np.isnan(chg) else np.nan
        val = num(r.get("成交金額(元)", r.get("成交金額")))
        out.append((c, close, close / ref - 1 if ref and ref > 0 else np.nan, val))
    return pd.DataFrame(out, columns=["code", "close", "ret", "value"])


def parse_insti(rows: list[dict], code_key: str) -> pd.DataFrame:
    if not rows:
        return pd.DataFrame(columns=["code", "fnet", "tnet"])
    f = list(rows[0].keys())
    # 2017/12 後欄名為「外陸資買賣超股數(不含外資自營商)」，含「自營」字樣，要優先比對
    fk = pick(f, "不含外資自營商", any_of=("買賣超", "淨買")) or pick(f, "外", any_of=("買賣超", "淨買"), exclude=("自營",))
    tk = pick(f, "投信", any_of=("買賣超", "淨買"))
    return pd.DataFrame([(str(r.get(code_key, "")).strip(), num(r.get(fk)), num(r.get(tk))) for r in rows],
                        columns=["code", "fnet", "tnet"])


def parse_qfii(rows: list[dict], code_key: str) -> pd.DataFrame:
    if not rows:
        return pd.DataFrame(columns=["code", "fhold"])
    k = pick(list(rows[0].keys()), "持股比")
    return pd.DataFrame([(str(r.get(code_key, "")).strip(), num(r.get(k))) for r in rows], columns=["code", "fhold"])


def tpex_qfii_rows(d: date) -> list[dict]:
    return _tpex("insti/qfii", d) or []


def _try(fn, *a, tries: int = 2, **kw):
    for i in range(tries):
        try:
            return fn(*a, **kw)
        except Exception as e:  # noqa: BLE001
            if i == tries - 1:
                raise
            print(f"  重試 {fn.__name__}: {type(e).__name__}", flush=True)
            time.sleep(60)


def fetch_day(d: date) -> tuple[pd.DataFrame | None, list[str]]:
    """回傳當日面板（非交易日 None）與缺漏來源名。"""
    miss = []
    tw = _try(_twse, "afterTrading/MI_INDEX", d, "每日收盤行情", type="ALLBUT0999")
    if not tw:
        return None, []
    parts = []
    a = parse_twse_price(tw).assign(mkt="L")
    try:
        b = parse_tpex_price(_try(tpex_price_rows, d)).assign(mkt="O")
    except Exception:  # noqa: BLE001
        b, _ = pd.DataFrame(columns=a.columns), miss.append("tpex_price")
    for name, fn, key, parser, mkt in [
        ("twse_insti", lambda: _twse("fund/T86", d, selectType="ALLBUT0999"), "證券代號", parse_insti, "L"),
        ("tpex_insti", lambda: _tpex("insti/dailyTrade", d, type="Daily", sect="EW"), "代號", parse_insti, "O"),
        ("twse_qfii", lambda: _twse("fund/MI_QFIIS", d, selectType="ALLBUT0999"), "證券代號", parse_qfii, "L"),
        ("tpex_qfii", lambda: tpex_qfii_rows(d), "代號", parse_qfii, "O"),
    ]:
        try:
            parts.append((mkt, parser(_try(fn) or [], key)))
        except Exception:  # noqa: BLE001
            miss.append(name)
    px = pd.concat([a, b], ignore_index=True)
    px = px[px["code"] != ""].drop_duplicates("code")
    for mkt, df in parts:
        df = df.drop_duplicates("code")
        cols = [c for c in df.columns if c != "code"]
        px = px.merge(df, on="code", how="left", suffixes=("", "_n"))
        for c in cols:
            if c + "_n" in px:
                px[c] = px[c].fillna(px.pop(c + "_n"))
    for c in ("fnet", "tnet", "fhold"):
        if c not in px:
            px[c] = np.nan
    px.insert(0, "date", pd.Timestamp(d))
    return px, miss


def keep_code(c: str) -> bool:
    """普通股（四碼 1–9 開頭）＋基準 0050。"""
    return c == "0050" or bool(re.fullmatch(r"[1-9]\d{3}", c))


def run_daily(start: date, end: date, out: Path) -> int:
    frames, missing, n = [], [], 0
    d = start
    while d <= end:
        if d.weekday() < 5:
            try:
                df, miss = fetch_day(d)
            except Exception as e:  # noqa: BLE001
                df, miss = None, [f"twse_price:{type(e).__name__}"]
            if miss:
                missing.append(f"{d}:{','.join(miss)}")
            if df is not None:
                df = df[df["code"].map(keep_code)]
                frames.append(df)
                n += 1
                if n % 20 == 0:
                    print(f"{d} 累計 {n} 交易日", flush=True)
        d += timedelta(days=1)
    if frames:
        allf = pd.concat(frames, ignore_index=True)
        for c in ("close", "ret", "value", "fnet", "tnet", "fhold"):
            allf[c] = allf[c].astype("float32" if c in ("ret", "fhold") else "float64")
        out.parent.mkdir(parents=True, exist_ok=True)
        allf.to_parquet(out, index=False)
    print(f"交易日 {n}，缺漏 {len(missing)}")
    for m in missing[:50]:
        print("  缺", m)
    return n


def run_insti(year: int, src: Path, out: Path) -> int:
    """只重抓法人買賣超，覆寫既有日面板的 fnet/tnet（修正欄位比對用）。"""
    df = pd.read_parquet(src)
    miss = 0
    for d in sorted(df["date"].unique()):
        d = pd.Timestamp(d).date()
        parts = []
        for fn, key in ((lambda: _twse("fund/T86", d, selectType="ALLBUT0999"), "證券代號"),
                        (lambda: _tpex("insti/dailyTrade", d, type="Daily", sect="EW"), "代號")):
            try:
                parts.append(parse_insti(_try(fn) or [], key))
            except Exception:  # noqa: BLE001
                miss += 1
        if not parts:
            continue
        ins = pd.concat(parts).drop_duplicates("code").set_index("code")
        m = df["date"] == pd.Timestamp(d)
        for c in ("fnet", "tnet"):
            df.loc[m, c] = df.loc[m, "code"].map(ins[c]).values
    out.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(out, index=False)
    nz = float((df["fnet"].fillna(0) != 0).mean())
    print(f"{year} 法人重抓 {df['date'].nunique()} 日，缺 {miss}，外資非零比例 {nz:.2f}")
    return int(df["date"].nunique())


# ---------- 月營收（MOPS 靜態檔） ----------
def _flat(df: pd.DataFrame) -> pd.DataFrame:
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = [str(c[-1]) for c in df.columns]
    df.columns = [re.sub(r"\s+", "", str(c)) for c in df.columns]
    return df


def parse_revenue_html(html: str) -> pd.DataFrame:
    out = []
    for t in pd.read_html(io.StringIO(html)):
        t = _flat(t)
        ck, rk, lk = pick(list(t.columns), "代號"), pick(list(t.columns), "當月營收", exclude=("累計",)), \
            pick(list(t.columns), "去年當月營收")
        if not (ck and rk and lk):
            continue
        df = pd.DataFrame({"code": t[ck].astype(str).str.strip(), "rev": t[rk].map(num), "rev_ly": t[lk].map(num)})
        out.append(df[df["code"].str.fullmatch(r"[1-9]\d{3}")])
    return pd.concat(out, ignore_index=True) if out else pd.DataFrame(columns=["code", "rev", "rev_ly"])


def run_revenue(year: int, out: Path, upto: date) -> int:
    rows = []
    for m in range(1, 13):
        if date(year, m, 1) >= upto.replace(day=1):
            break
        for typ in ("sii", "otc"):
            for k in (0, 1):
                url = f"{MOPS}/nas/t21/{typ}/t21sc03_{year - 1911}_{m}_{k}.html"
                try:
                    time.sleep(2)
                    r = http.get(url)
                    r.encoding = "big5"
                    df = parse_revenue_html(r.text)
                except Exception as e:  # noqa: BLE001
                    print(f"  缺 {year}-{m:02d} {typ}_{k}: {type(e).__name__}")
                    continue
                rows.append(df.assign(ym=year * 100 + m))
    if not rows:
        return 0
    df = pd.concat(rows, ignore_index=True).drop_duplicates(["ym", "code"], keep="last")
    out.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(out, index=False)
    print(f"{year} 月營收 {len(df)} 筆，{df['ym'].nunique()} 個月")
    return len(df)


# ---------- 季報彙總（MOPS ajax_t163sb04 損益、t163sb05 資產負債） ----------
def parse_fin_html(html: str, kind: str) -> pd.DataFrame:
    out = []
    try:
        tables = pd.read_html(io.StringIO(html))
    except ValueError:
        return pd.DataFrame(columns=["code", kind])
    for t in tables:
        t = _flat(t)
        cols = list(t.columns)
        ck = pick(cols, "代號")
        if kind == "ni":
            vk = pick(cols, "母公司業主", any_of=("淨利", "純益", "損益"), exclude=("綜合",))
        else:
            vk = pick(cols, "母公司業主", "權益")
        if not (ck and vk):
            continue
        df = pd.DataFrame({"code": t[ck].astype(str).str.strip(), kind: t[vk].map(num)})
        out.append(df[df["code"].str.fullmatch(r"[1-9]\d{3}")])
    return pd.concat(out, ignore_index=True) if out else pd.DataFrame(columns=["code", kind])


def run_fin(year: int, out: Path) -> int:
    rows = []
    for s in range(1, 5):
        parts = {}
        for typ in ("sii", "otc"):
            for tb, kind in (("04", "ni"), ("05", "equity")):
                data = dict(encodeURIComponent=1, step=1, firstin=1, off=1, isQuery="Y", TYPEK=typ,
                            year=year - 1911, season=f"{s:02d}")
                try:
                    time.sleep(3)
                    r = http.get(f"{MOPS}/mops/web/ajax_t163sb{tb}", data=data, timeout=90)
                    r.encoding = "utf-8"
                    if "SECURITY" in r.text.upper()[:3000]:
                        time.sleep(90)
                        r = http.get(f"{MOPS}/mops/web/ajax_t163sb{tb}", data=data, timeout=90)
                        r.encoding = "utf-8"
                    df = parse_fin_html(r.text, kind)
                except Exception as e:  # noqa: BLE001
                    print(f"  缺 {year}Q{s} {typ} {tb}: {type(e).__name__}")
                    continue
                parts.setdefault(kind, []).append(df)
        if "ni" in parts and "equity" in parts:
            ni = pd.concat(parts["ni"]).drop_duplicates("code")
            eq = pd.concat(parts["equity"]).drop_duplicates("code")
            m = ni.merge(eq, on="code", how="outer").rename(columns={"ni": "ni_ytd"})
            if len(m):
                rows.append(m.assign(year=year, season=s))
    if not rows:
        print(f"{year} 季報 0 筆")
        return 0
    df = pd.concat(rows, ignore_index=True)
    out.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(out, index=False)
    print(f"{year} 季報 {len(df)} 筆，{df['season'].nunique()} 季")
    return len(df)


# ---------- 除權息 ----------
def roc_date(s: str) -> pd.Timestamp | None:
    m = re.match(r"(\d{2,3})\D+(\d{1,2})\D+(\d{1,2})", str(s))
    return pd.Timestamp(int(m[1]) + 1911, int(m[2]), int(m[3])) if m else None


def parse_exright(rows: list[dict]) -> pd.DataFrame:
    out = []
    for r in rows:
        f = list(r.keys())
        dk, ck, rk = pick(f, "日期"), pick(f, "代號"), pick(f, "除權息參考價")
        d = roc_date(r.get(dk)) if dk else None
        ref = num(r.get(rk)) if rk else np.nan
        if d is not None and ref > 0:
            out.append((d, str(r.get(ck, "")).strip(), ref))
    return pd.DataFrame(out, columns=["date", "code", "ref"])


def run_exright(year: int, out: Path) -> int:
    rows = []
    j = http.get("https://www.twse.com.tw/rwd/zh/exRight/TWT49U",
                 params={"startDate": f"{year}0101", "endDate": f"{year}1231", "response": "json"}).json()
    rows += twse_json(j) or []
    j = http.get("https://www.tpex.org.tw/www/zh-tw/bulletin/exDailyQ",
                 params={"startDate": f"{year}/01/01", "endDate": f"{year}/12/31", "response": "json"}).json()
    for t in j.get("tables") or []:
        rows += [dict(zip(t.get("fields") or [], x)) for x in t.get("data") or []]
    df = parse_exright(rows).drop_duplicates(["date", "code"])
    if df.empty:
        return 0
    out.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(out, index=False)
    print(f"{year} 除權息 {len(df)} 筆")
    return len(df)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("kind", choices=["daily", "insti", "revenue", "fin", "exright"])
    ap.add_argument("--src", help="insti：既有日面板路徑")
    ap.add_argument("--year", type=int, required=True)
    ap.add_argument("--start")
    ap.add_argument("--end")
    ap.add_argument("--out", default="factor/panel")
    a = ap.parse_args(argv)
    out = Path(a.out)
    today = date.today()
    if a.kind == "daily":
        s = date.fromisoformat(a.start) if a.start else date(a.year, 1, 1)
        e = date.fromisoformat(a.end) if a.end else min(date(a.year, 12, 31), today)
        n = run_daily(s, e, out / f"daily_{a.year}.parquet")
    elif a.kind == "revenue":
        n = run_revenue(a.year, out / f"revenue_{a.year}.parquet", today)
    elif a.kind == "insti":
        n = run_insti(a.year, Path(a.src), out / f"daily_{a.year}.parquet")
    elif a.kind == "exright":
        n = run_exright(a.year, out / f"exright_{a.year}.parquet")
    else:
        n = run_fin(a.year, out / f"fin_{a.year}.parquet")
    sys.exit(0 if n else 1)


if __name__ == "__main__":
    main()
