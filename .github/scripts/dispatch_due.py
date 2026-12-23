"""排程備援：GitHub 內建排程沒觸發時，由外部每 15 分鐘呼叫 scheduler，
讀各 workflow 自己的 cron，補 dispatch 過去 WINDOW 分鐘內該跑卻沒跑的。"""
import datetime as dt, glob, json, os, re, subprocess, sys

WINDOW = int(os.environ.get("WINDOW", "15"))
REPO = os.environ.get("GITHUB_REPOSITORY", "")
EXTRA = {("data-daily.yml", "30 11 * * 1-5"): {"retry": "true"}}


def field_ok(spec, v):
    for part in spec.split(","):
        step = 1
        if "/" in part:
            part, s = part.split("/"); step = int(s)
        if part == "*":
            lo, hi = 0, 99
        elif "-" in part:
            lo, hi = map(int, part.split("-"))
        else:
            lo = hi = int(part)
        if lo <= v <= hi and (v - lo) % step == 0:
            return True
    return False


def match(cron, t):
    m, h, d, mo, wd = cron.split()
    return (field_ok(m, t.minute) and field_ok(h, t.hour) and field_ok(d, t.day)
            and field_ok(mo, t.month) and field_ok(wd, (t.isoweekday() % 7)))


def crons(path):
    txt = open(path, encoding="utf-8").read()
    return re.findall(r'cron:\s*"([^"]+)"', txt)


def gh(*a):
    return subprocess.run(["gh", *a], capture_output=True, text=True)


def ran_since(wf, since):
    r = gh("api", f"repos/{REPO}/actions/workflows/{wf}/runs?per_page=10&created=>={since:%Y-%m-%dT%H:%M:%SZ}",
           "--jq", '[.workflow_runs[]|select(.conclusion!="cancelled")]|length')
    return r.returncode == 0 and r.stdout.strip() not in ("", "0")


def main():
    now = dt.datetime.now(dt.timezone.utc).replace(second=0, microsecond=0)
    start = now - dt.timedelta(minutes=WINDOW - 1)
    me = os.path.basename(os.environ.get("SELF", "scheduler.yml"))
    for path in sorted(glob.glob(".github/workflows/*.yml")):
        wf = os.path.basename(path)
        if wf == me:
            continue
        for c in crons(path):
            due = [start + dt.timedelta(minutes=i) for i in range(WINDOW) if match(c, start + dt.timedelta(minutes=i))]
            if not due:
                continue
            if ran_since(wf, due[0]):
                print(f"略過 {wf}（已有執行）"); continue
            args = ["workflow", "run", wf, "-R", REPO, "--ref", "main"]
            for k, v in EXTRA.get((wf, c), {}).items():
                args += ["-f", f"{k}={v}"]
            r = gh(*args)
            print(f"dispatch {wf} [{c}] -> {'ok' if r.returncode == 0 else r.stderr.strip()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
