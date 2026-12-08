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


if __name__ == "__main__":
    cmd, arg = sys.argv[1], sys.argv[2]
    {"diag": diag}[cmd](arg)
