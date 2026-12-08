"""共用 HTTP：重試、退避、節流（證交所抓太快會被擋）。"""
from __future__ import annotations
import time
import requests

UA = "Mozilla/5.0 (compatible; twalert/0.1)"
_last = {"t": 0.0}
MIN_GAP = 3.0  # 秒；同一 run 內請求間隔


class FetchError(RuntimeError):
    pass


def get(url: str, *, params=None, data=None, retries: int = 3, timeout: int = 30,
        encoding: str | None = None) -> requests.Response:
    err = None
    for i in range(retries):
        wait = MIN_GAP - (time.time() - _last["t"])
        if wait > 0:
            time.sleep(wait)
        try:
            _last["t"] = time.time()
            if data is not None:
                r = requests.post(url, params=params, data=data, timeout=timeout, headers={"User-Agent": UA})
            else:
                r = requests.get(url, params=params, timeout=timeout, headers={"User-Agent": UA})
            if r.status_code == 200:
                if encoding:
                    r.encoding = encoding
                return r
            err = f"HTTP {r.status_code}"
        except requests.RequestException as e:  # 網路錯誤
            err = f"{type(e).__name__}: {e}"
        time.sleep(5 * (i + 1))
    raise FetchError(f"{url} 失敗：{err}")
