"""Offline end-to-end test of the whole flow, with no network:

    LINE webhook -> bot -> meter.service (school system faked) -> bot -> LINE reply / push

The school crawler and the LINE API are replaced with fakes.  Run:  ./venv/bin/python tests/test_flow.py
"""
import base64
import hashlib
import hmac
import json
import os
import sys
import tempfile
import time

TMP = tempfile.mkdtemp(prefix='dormbot-test-')
os.environ.update({
    'LINE_CHANNEL_SECRET': 'test-secret', 'LINE_CHANNEL_ACCESS_TOKEN': 'test-token',
    'METER_DB': os.path.join(TMP, 'meter.db'), 'BOT_DB': os.path.join(TMP, 'bot.db'),
    'PUBLIC_URL': 'https://example.test', 'LOW_BALANCE': '100',
})
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from bot import bot_db, flex_chart, linebot_app
from common import config
from meter import service as meter

# ---------- fakes ----------
PHONES = {'D203': '0912345678', 'B106': '0911111111'}   # what the school system accepts
balances = {'D203': 150.0, 'B106': 800.0}
school_down = False

def fake_query_dorm(room, phone):
    if school_down:
        return {'success': False, 'error': 'HTTPConnectionPool: Max retries exceeded'}
    if PHONES.get(room) != phone:
        return {'success': False, 'error': 'Cannot find input: ctl00$Content$BootstrapFormLayout1$edStudent'}
    return {'success': True, 'student': '王小明', 'balance': f'{balances[room]:,.1f}', 'query_time': '2026/11/25 15:30'}

meter.query_dorm = fake_query_dorm

sent = []   # (kind, reply token or user id, [texts / chart alt texts])
def _fmt(messages):
    return [getattr(m, 'text', None) or m.alt_text for m in messages]
linebot_app._reply = lambda token, messages: sent.append(('reply', token, _fmt(messages)))
linebot_app._push = lambda user, messages: sent.append(('push', user, _fmt(messages)))
linebot_app._show_loading = lambda user: None

def run_meter():
    """What the meter's worker thread does, here in the test thread."""
    while meter.run_next(block=False):
        pass

client = linebot_app.app.test_client()

def line_says(user, text, token, run=True):
    body = json.dumps({'destination': 'Ubot', 'events': [{
        'type': 'message', 'mode': 'active', 'timestamp': int(time.time() * 1000),
        'source': {'type': 'user', 'userId': user}, 'webhookEventId': token, 'replyToken': token,
        'deliveryContext': {'isRedelivery': False},
        'message': {'type': 'text', 'id': '1', 'text': text, 'quoteToken': 'q'}}]})
    sig = base64.b64encode(hmac.new(b'test-secret', body.encode(), hashlib.sha256).digest()).decode()
    r = client.post('/callback', data=body, headers={'X-Line-Signature': sig, 'Content-Type': 'application/json'})
    assert r.status_code == 200, r.data
    if run:
        run_meter()

def since(n):
    return sent[n:]

def scheduled_update(**new_balances):
    balances.update(new_balances)
    n = len(sent)
    meter.schedule_updates(linebot_app.on_update)
    run_meter()
    return since(n)

passed = 0
def ok(name, cond, detail=''):
    global passed
    if not cond:
        print(f'FAIL  {name}\n      {detail}')
        sys.exit(1)
    passed += 1
    print(f'PASS  {name}')

# ---------- scenarios ----------
line_says('U1', '你好', 't1')
ok('unknown text -> help', sent[-1] == ('reply', 't1', [linebot_app.HELP]), sent[-1])

r = client.post('/callback', data='{}', headers={'X-Line-Signature': 'bad'})
ok('bad signature -> 400', r.status_code == 400, r.status_code)

line_says('U1', '查詢', 't2')
ok('query before binding -> asks to bind', '還沒有綁定' in sent[-1][2][0], sent[-1])

line_says('U1', '綁定 D203', 't3')
ok('bind with bad format -> usage', '格式' in sent[-1][2][0], sent[-1])

line_says('U1', '綁定 D203 0900000000', 't4')
ok('bind with wrong phone -> failure reply', sent[-1][:2] == ('reply', 't4') and '綁定失敗：查無資料' in sent[-1][2][0], sent[-1])
ok('wrong phone is not stored', bot_db.get_room('U1') is None and meter.get_phone('D203') is None)

n = len(sent)
line_says('U1', '綁定 d203 0912345678', 't5', run=False)
ok('webhook answers before the school system is read', since(n) == [] and not meter.jobs.empty(), since(n))
run_meter()
ok('bind -> success reply with balance', sent[-1][:2] == ('reply', 't5') and '綁定成功' in sent[-1][2][0]
   and '150' in sent[-1][2][0], sent[-1])
ok('bind stored on both sides', bot_db.get_room('U1') == 'D203' and meter.get_phone('D203') == '0912345678')

line_says('U1', '查詢', 't6')
ok('query -> balance reply', sent[-1][:2] == ('reply', 't6') and '儲值餘額：150 元' in sent[-1][2][0]
   and '偏低' not in sent[-1][2][0], sent[-1])

line_says('U2', '綁定 D203 0912345678', 't7')
ok('roommate binds the same room', set(bot_db.users_in_room('D203')) == {'U1', 'U2'})

out = scheduled_update(D203=120.0)
ok('update above threshold -> no push', out == [], out)
out = scheduled_update(D203=90.0)
ok('update drops below threshold -> alert both roommates',
   sorted(m[1] for m in out) == ['U1', 'U2'] and all(m[0] == 'push' and '只剩 90' in m[2][0] for m in out), out)
out = scheduled_update(D203=80.0)
ok('still low -> no repeated alert', out == [], out)
out = scheduled_update(D203=500.0)
ok('recharge -> no push, alert re-armed', out == [] and not bot_db.get_alerted('D203'), out)
out = scheduled_update(D203=99.0)
ok('drops again -> alert again', len(out) == 2 and '只剩 99' in out[0][2][0], out)

school_down = True
n = len(bot_db.get_records('D203'))
out = scheduled_update()
ok('school system down during a poll -> no push, nothing recorded', out == [] and len(bot_db.get_records('D203')) == n, out)
line_says('U1', '查詢', 't8')
ok('school system down -> friendly failure reply', sent[-1] == ('reply', 't8', ['查詢失敗：宿舍電費系統暫時無法連線，請稍後再試']), sent[-1])
school_down = False

real_crawl = meter.crawl
meter.crawl = lambda room, phone: 1 / 0
line_says('U1', '查詢', 't9')
ok('crash while reading -> the user still gets an answer', sent[-1] == ('reply', 't9', ['查詢失敗：查詢時發生錯誤，請稍後再試']), sent[-1])
meter.crawl = real_crawl

line_says('U1', '圖表', 't10')
kind, token, items = sent[-1]
ok('chart -> text + drawn chart', kind == 'reply' and len(items) == 2 and '目前餘額：99 元' in items[0]
   and items[1] == 'D203 過去 24 小時餘額圖表', sent[-1])
ok('chart: 24h usage counts drops only (recharge ignored)', '用掉約 471.0 元' in items[0], items[0])  # 150→120→90→80 (60) + 500→99 (401)
ok('fresh data -> no stale warning', '資料只到' not in items[0], items[0])
ok('data older than two updates -> stale warning', '資料只到 11/25 22:00' in linebot_app.stale_note('2026-11-25 22:00:00'))
leaks = ['/charts/../bot.db', '/data/bot.db', '/bot.db', '/meter.db', '/.env']
ok('databases and .env are not served',
   os.path.exists(config.BOT_DB) and all(client.get(p).status_code == 404 for p in leaks),
   [(p, client.get(p).status_code) for p in leaks])

def drawn(records):
    """(line boxes, all texts, JSON size) of the drawn chart."""
    contents = flex_chart.balance_chart('D203', records, bot_db.TIME_FMT).to_dict()['contents']
    raw = json.dumps(contents)
    assert 'http' not in raw, 'the chart must not depend on any URL'
    plot = contents['body']['contents'][2]['contents'][1]['contents']
    line = [b for b in plot if b['backgroundColor'] in (flex_chart.LINE, flex_chart.NO_DATA)]
    return line, json.dumps(contents, ensure_ascii=False), len(raw)
px = lambda b, k: int(b[k][:-2])
day = [(f'2026-11-25 {i // 12:02d}:{i % 12 * 5:02d}:00', 200 - i * 0.1) for i in range(288)]
line, texts, size = drawn(day)
ok('drawn chart: full day stays under the 30 KB LINE limit', len(line) == flex_chart.COLUMNS and size < 30000, (len(line), size))
ok('drawn chart: neighbouring pieces touch, so the line has no holes',
   all(px(a, 'offsetTop') <= px(b, 'offsetTop') + px(b, 'height') and px(b, 'offsetTop') <= px(a, 'offsetTop') + px(a, 'height')
       for a, b in zip(line, line[1:])), line)
ok('drawn chart: falling balance goes down, with value and hour labels',
   px(line[0], 'offsetTop') < 15 and px(line[-1], 'offsetTop') > 165 and '"180"' in texts and '"03:00"' in texts, (line[0], line[-1]))
ok('drawn chart: complete data has no gap note', '沒有資料' not in texts)
line, texts, _ = drawn(day[:60] + day[200:])
ok('drawn chart: a period without data is shown in the light colour',
   '沒有資料' in texts and {b['backgroundColor'] for b in line} == {flex_chart.LINE, flex_chart.NO_DATA})
ok('drawn chart: one record, equal times or a flat balance still draw',
   all(len(drawn(r)[0]) == flex_chart.COLUMNS for r in (day[:1], [day[0], day[0]], [(t, 5) for t, _ in day[:3]])))

n = len(sent)
linebot_app.daily_report()
out = since(n)
ok('daily report -> push text + chart to each user',
   sorted(m[1] for m in out) == ['U1', 'U2'] and all(m[0] == 'push' and '[每日報表]' in m[2][0] and len(m[2]) == 2 for m in out), out)

linebot_app.REPLY_TOKEN_TTL = 0
line_says('U1', '查詢', 't11')
ok('slow answer (reply token too old) -> sent as push', sent[-1][:2] == ('push', 'U1') and '儲值餘額' in sent[-1][2][0], sent[-1])
linebot_app.REPLY_TOKEN_TTL = 50

line_says('U2', '解除綁定', 't12')
ok('unbind with a roommate left -> meter keeps the room',
   bot_db.get_room('U2') is None and meter.get_phone('D203') == '0912345678', sent[-1])
line_says('U1', '綁定 B106 0911111111', 't13')
ok('rebinding to another room -> old room forgotten by the meter',
   bot_db.get_room('U1') == 'B106' and meter.get_phone('D203') is None and meter.get_phone('B106'), sent[-1])
line_says('U1', '解除綁定', 't14')
ok('last user unbinds -> meter forgets the phone', meter.get_phone('B106') is None and meter.all_rooms() == [])
ok('nothing left in the meter queue', meter.jobs.empty())

print(f'\nAll {passed} checks passed.  (temp data in {TMP})')
