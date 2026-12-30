#!/usr/bin/env python3
"""台銀美金即期匯率通知（由 usd-rate.yml 平日台北 9–16 點每小時呼叫）。
讀台銀牌告 CSV（rate.bot.com.tw/xrt/flcsv/0/day），寫出要送的訊息到 OUT_FILE（沒有要送就不寫）。
- 即期買入 ≥ 33.00：當天第一次送門檻通知
- 9 點那輪（或當天第一次成功、12 點前）送早報；16 點那輪送晚報
- 連續讀取失敗兩次以上只通知一次；恢復後重新計
狀態存在 STATE（由 actions/cache 保存）。公開日誌只印牌告數字，不印其他。
MODE=test 只檢查讀不讀得到、解析是否成功，不寫訊息、不改狀態。
"""
import csv, datetime as dt, io, json, os, re, sys, urllib.request

URL = 'https://rate.bot.com.tw/xrt/flcsv/0/day'
THRESHOLD = 33.00
TZ = dt.timezone(dt.timedelta(hours=8))
now = dt.datetime.now(TZ)
today = now.strftime('%Y-%m-%d')
MODE = os.environ.get('MODE', 'auto')
STATE = os.environ.get('STATE', '.fx-state/state.json')
OUT_FILE = os.environ.get('OUT_FILE', 'fx-msg.txt')

def load():
    try:
        return json.load(open(STATE, encoding='utf-8'))
    except Exception:
        return {}

def save(s):
    os.makedirs(os.path.dirname(STATE) or '.', exist_ok=True)
    json.dump(s, open(STATE, 'w', encoding='utf-8'), ensure_ascii=False)

def fetch():
    req = urllib.request.Request(URL, headers={'User-Agent': 'usd-rate-check (GitHub Actions)'})
    with urllib.request.urlopen(req, timeout=30) as r:
        body = r.read().decode('utf-8-sig', errors='replace')
        disp = r.headers.get('Content-Disposition', '')
        if MODE == 'test':  # 只印公開牌告的格式，方便排查
            print('HTTP', r.status, r.headers.get('Content-Type', ''), '| disposition:', disp[:80])
            print('開頭：', body[:160].replace('\n', ' / '))
    m = re.search(r'@(\d{12})', disp)
    board = dt.datetime.strptime(m.group(1), '%Y%m%d%H%M').replace(tzinfo=TZ) if m else None
    for row in csv.reader(io.StringIO(body)):
        if row and row[0].strip() == 'USD':
            buy = float(row[3])
            i = [c.strip() for c in row].index('本行賣出')
            sell = float(row[i + 2])
            return buy, sell, board
    raise ValueError('找不到 USD')

def write(msg):
    with open(OUT_FILE, 'a', encoding='utf-8') as f:
        f.write(msg.strip() + '\n\n')

st = load()
try:
    buy, sell, board = fetch()
except Exception as e:
    print(f'讀取失敗：{type(e).__name__}')
    if MODE == 'test':
        sys.exit(1)
    st['fail'] = st.get('fail', 0) + 1
    if st['fail'] >= 2 and not st.get('fail_notified'):
        write('⚠️ 台銀美金匯率連續讀不到（已試 %d 次），恢復後會照常通知。' % st['fail'])
        st['fail_notified'] = True
    save(st)
    sys.exit(0)

print(f'USD 即期買入 {buy:.2f} 賣出 {sell:.2f} 牌告 {board:%Y-%m-%d %H:%M}' if board else f'USD 即期買入 {buy:.2f} 賣出 {sell:.2f}')
if MODE == 'test':
    sys.exit(0)
if st.get('fail_notified'):
    write('✅ 台銀美金匯率恢復讀取。')
st['fail'], st['fail_notified'] = 0, False

bdate = board.strftime('%Y-%m-%d') if board else today
btime = board.strftime('%m/%d %H:%M') if board else '時間不明'
if bdate != today:
    print('今天不是營業日（牌告不是今天），不通知')
    save(st)
    sys.exit(0)

day = st.get('day') or {}
if day.get('date') != today:
    if day.get('date'):
        st['prev'] = {'date': day['date'], 'buy': day['last_buy'], 'sell': day['last_sell']}
    day = {'date': today, 'hi': buy, 'lo': buy}
day['hi'], day['lo'] = max(day['hi'], buy), min(day['lo'], buy)
day['last_buy'], day['last_sell'] = buy, sell
st['day'] = day

hit = buy >= THRESHOLD
hit_line = f'已到 {THRESHOLD:.2f}' if hit else f'未到 {THRESHOLD:.2f}（差 {THRESHOLD - buy:.2f}）'
base = f'即期買入 {buy:.2f}｜即期賣出 {sell:.2f}｜牌告 {btime}'

if hit and st.get('hit_date') != today:
    write(f'🔔 美金即期買入到 {buy:.2f}（≥{THRESHOLD:.2f}）\n{base}\n提醒：換台幣等值 50 萬元以上要填外匯收支申報書。')
    st['hit_date'] = today
if now.hour <= 11 and st.get('am_date') != today:
    p = st.get('prev')
    prev = f"前一交易日（{p['date'][5:]}）收盤：買入 {p['buy']:.2f}、賣出 {p['sell']:.2f}" if p else '前一交易日收盤：還沒有紀錄'
    write(f'🌅 台銀美金早報\n{base}\n{prev}\n{hit_line}')
    st['am_date'] = today
if now.hour >= 16 and st.get('pm_date') != today:
    write(f'🌇 台銀美金晚報\n{base}\n今日即期買入 最高 {day["hi"]:.2f}、最低 {day["lo"]:.2f}\n{hit_line}')
    st['pm_date'] = today
save(st)
