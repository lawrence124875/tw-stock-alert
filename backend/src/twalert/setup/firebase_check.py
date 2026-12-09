"""Firebase 設定檢查／App 設定產生（只用服務帳戶，不印任何金鑰到日誌）。
python -m twalert.setup.firebase_check diag OUT.json   → 寫入檢查結果（給私人 repo）
python -m twalert.setup.firebase_check appcfg OUT_DIR  → 產生 Flutter 用 firebase_options.dart（建置時用，不進 repo）"""
from __future__ import annotations
import json
import os
import sys
from pathlib import Path

import google.auth.transport.requests
from google.oauth2 import service_account

SCOPES = ["https://www.googleapis.com/auth/cloud-platform", "https://www.googleapis.com/auth/firebase"]
FB = "https://firebase.googleapis.com/v1beta1/projects/{p}"
ANDROID_PKG = "tw.lclab.twsa"
IOS_BUNDLE = "tw.lclab.twsa"


def session():
    info = json.loads(os.environ["FIREBASE_SERVICE_ACCOUNT"])
    cred = service_account.Credentials.from_service_account_info(info, scopes=SCOPES)
    return google.auth.transport.requests.AuthorizedSession(cred), info["project_id"]


def diag(out: str) -> None:
    s, pid = session()
    res: dict = {"project_id": pid}

    def call(key, url, method="GET", **kw):
        r = s.request(method, url, **kw)
        print(f"{key}: HTTP {r.status_code}")
        try:
            res[key] = {"status": r.status_code, "body": r.json()}
        except ValueError:
            res[key] = {"status": r.status_code, "body": r.text[:2000]}
        return r

    base = FB.format(p=pid)
    call("android_apps", base + "/androidApps")
    call("ios_apps", base + "/iosApps")
    call("web_apps", base + "/webApps")
    rel = call("rules_release", f"https://firebaserules.googleapis.com/v1/projects/{pid}/releases/cloud.firestore")
    if rel.ok:
        call("rules_source", f"https://firebaserules.googleapis.com/v1/{rel.json()['rulesetName']}")
    call("auth_config", f"https://identitytoolkit.googleapis.com/admin/v2/projects/{pid}/config")
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    Path(out).write_text(json.dumps(res, ensure_ascii=False, indent=1), "utf-8")
    anon = res.get("auth_config", {}).get("body", {})
    anon = isinstance(anon, dict) and anon.get("signIn", {}).get("anonymous", {}).get("enabled")
    print(f"anonymous_auth_enabled: {bool(anon)}")


MARK = "// twsa-readonly"
BLOCK = """
    // twsa-readonly：台股 App 只讀 twsa_ 開頭資料（寫入只由 Actions 服務帳戶，規則不影響其他 App）
    match /{col}/{doc=**} {
      allow read: if col.matches('twsa_.*');
    }
"""
ANCHOR = "match /databases/{database}/documents {"
MARK2 = "// twsa-settings"
_N = "request.resource.data.{k} is number && request.resource.data.{k} >= 10000 && request.resource.data.{k} <= 1000000000"
BLOCK2 = """
    // twsa-settings：台股 App 設定頁只能改三個虛擬帳戶本金（數字、1 萬～10 億），其他欄位一律拒絕
    match /twsa_settings/accounts {
      allow write: if request.resource.data.keys().hasOnly(['short', 'long', 'us_etf', 'updated'])
        && (!('short' in request.resource.data) || (""" + _N.format(k="short") + """))
        && (!('long' in request.resource.data) || (""" + _N.format(k="long") + """))
        && (!('us_etf' in request.resource.data) || (""" + _N.format(k="us_etf") + """));
    }
"""


def add_rule(src: str) -> str | None:
    """在既有規則中附加 twsa_ 只讀段落與本金設定段落；都已存在回 None。"""
    out = src
    for mark, block in ((MARK, BLOCK), (MARK2, BLOCK2)):
        if mark not in out:
            i = out.index(ANCHOR) + len(ANCHOR)
            out = out[:i] + "\n" + block + out[i:]
    return None if out == src else out


def rules(_arg: str) -> None:
    s, pid = session()
    rr = f"https://firebaserules.googleapis.com/v1/projects/{pid}"
    rel = s.get(rr + "/releases/cloud.firestore").json()
    cur = s.get(f"https://firebaserules.googleapis.com/v1/{rel['rulesetName']}").json()
    f = cur["source"]["files"][0]
    new = add_rule(f["content"])
    if new is None:
        print("規則已存在，略過")
        return
    r = s.post(rr + "/rulesets", json={"source": {"files": [{"name": f["name"], "content": new}]}})
    r.raise_for_status()
    r2 = s.patch(rr + "/releases/cloud.firestore",
                 json={"release": {"name": rel["name"], "rulesetName": r.json()["name"]}})
    r2.raise_for_status()
    print(f"已發布新規則（舊版 {rel['rulesetName'].split('/')[-1]} 可還原）")


def _wait(s, op: dict) -> dict:
    import time
    while not op.get("done"):
        time.sleep(3)
        op = s.get(f"https://firebase.googleapis.com/v1beta1/{op['name']}").json()
    if "error" in op:
        raise RuntimeError(op["error"])
    return op["response"]


def _app(s, base, kind, key, val, name):
    apps = s.get(f"{base}/{kind}").json().get("apps", [])
    for a in apps:
        if a.get(key) == val:
            return a
    r = s.post(f"{base}/{kind}", json={key: val, "displayName": name})
    r.raise_for_status()
    return _wait(s, r.json())


def appcfg(out: str) -> None:
    """登記 Android/iOS App（若無）並輸出 --dart-define-from-file 用的 JSON（含用戶端 API key，勿印出）。"""
    import base64
    import plistlib
    s, pid = session()
    base = FB.format(p=pid)
    a = _app(s, base, "androidApps", "packageName", ANDROID_PKG, "台股外資追蹤 Android")
    i = _app(s, base, "iosApps", "bundleId", IOS_BUNDLE, "台股外資追蹤 iOS")
    gs = json.loads(base64.b64decode(s.get(f"{base}/androidApps/{a['appId']}/config").json()["configFileContents"]))
    pl = plistlib.loads(base64.b64decode(s.get(f"{base}/iosApps/{i['appId']}/config").json()["configFileContents"]))
    client = next(c for c in gs["client"] if c["client_info"]["android_client_info"]["package_name"] == ANDROID_PKG)
    cfg = {"FB_PROJECT_ID": pid, "FB_SENDER_ID": gs["project_info"]["project_number"],
           "FB_BUCKET": gs["project_info"].get("storage_bucket", ""),
           "FB_ANDROID_APP_ID": client["client_info"]["mobilesdk_app_id"],
           "FB_ANDROID_API_KEY": client["api_key"][0]["current_key"],
           "FB_IOS_APP_ID": pl["GOOGLE_APP_ID"], "FB_IOS_API_KEY": pl["API_KEY"], "FB_IOS_BUNDLE": IOS_BUNDLE}
    Path(out).write_text(json.dumps(cfg), "utf-8")
    print("App 設定已產生（不印內容）")


if __name__ == "__main__":
    cmd, arg = sys.argv[1], (sys.argv[2] if len(sys.argv) > 2 else "")
    {"diag": diag, "rules": rules, "appcfg": appcfg}[cmd](arg)
