"""排程準點檢查：GitHub 內建排程延遲超過 LATE_MIN 分鐘就回傳 1（由 scheduler 準時補跑，避免錯時或重複執行）。"""
import datetime as dt, os, sys
sys.path.insert(0, os.path.dirname(__file__))
from dispatch_due import match

LATE_MIN = int(os.environ.get("LATE_MIN", "10"))


def lateness(cron, now):
    t = now.replace(second=0, microsecond=0)
    for i in range(60 * 24 * 8):
        if match(cron, t - dt.timedelta(minutes=i)):
            return i
    return None


if __name__ == "__main__":
    cron = os.environ.get("CRON", "")
    late = lateness(cron, dt.datetime.now(dt.timezone.utc)) if cron else 0
    print(f"排程 [{cron}] 延遲 {late} 分鐘")
    sys.exit(1 if late is not None and late > LATE_MIN else 0)
