"""Offline end-to-end test of the whole flow, with no network:

    LINE webhook -> Msg-I -> (IoTtalk, simulated) -> Query-O -> DormMeter -> Balance-I
    -> IoTtalk -> Msg-O -> LINE reply / push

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
    'CHART_DIR': os.path.join(TMP, 'charts'), 'PUBLIC_URL': 'https://example.test',
})
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import SA_linebot
import SA_meter
from bot import bot_db, flex_chart, linebot_app, power_alert
from common import config

# ---------- fakes ----------
PHONES = {'D203': '0912345678', 'B106': '0911111111'}   # what the school system accepts
balances = {'D203': 150.0, 'B106': 800.0}

def fake_query_dorm(room, phone):
    if PHONES.get(room) != phone:
        return {'success': False, 'error': 'Cannot find input: ctl00$Content$BootstrapFormLayout1$edStudent'}
    return {'success': True, 'student': '王小明', 'balance': f'{balances[room]:,.1f}', 'query_time': '2026/11/25 15:30'}

SA_meter.query_dorm = fake_query_dorm

sent = []   # (kind, reply token or user id, [texts / chart alt texts])
def _fmt(messages):
    return [getattr(m, 'text', None) or m.alt_text for m in messages]
linebot_app._reply = lambda token, messages: sent.append(('reply', token, _fmt(messages)))
linebot_app._push = lambda user, messages: sent.append(('push', user, _fmt(messages)))
linebot_app._show_loading = lambda user: None

# ---------- simulated IoTtalk server ----------
crossed = []        # every sample that went through IoTtalk

def iottalk():
    for _ in range(100):
        moved = False
        cmd = SA_linebot.Msg_I()
        if cmd is not None:
            crossed.append(cmd)
            SA_meter.Query_O([cmd])
            moved = True
        while not SA_meter.jobs.empty():
            SA_meter.handle(SA_meter.jobs.get())
            moved = True
        res = SA_meter.Balance_I()
        if res is not None:
            crossed.append(res)
            SA_linebot.Msg_O([res])
            moved = True
        if not moved:
            return

client = linebot_app.app.test_client()

def line_says(user, text, token, deliver=True):
    body = json.dumps({'destination': 'Ubot', 'events': [{
        'type': 'message', 'mode': 'active', 'timestamp': int(time.time() * 1000),
        'source': {'type': 'user', 'userId': user}, 'webhookEventId': token, 'replyToken': token,
        'deliveryContext': {'isRedelivery': False},
        'message': {'type': 'text', 'id': '1', 'text': text, 'quoteToken': 'q'}}]})
    sig = base64.b64encode(hmac.new(b'test-secret', body.encode(), hashlib.sha256).digest()).decode()
    r = client.post('/callback', data=body, headers={'X-Line-Signature': sig, 'Content-Type': 'application/json'})
    assert r.status_code == 200, r.data
    if deliver:
        iottalk()

def since(n):
    return sent[n:]

def scheduled_update(**new_balances):
    balances.update(new_balances)
    n = len(sent)
    SA_meter.schedule_updates()
    iottalk()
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
ok('wrong phone is not stored', bot_db.get_room('U1') is None and SA_meter.get_phone('D203') is None)

line_says('U1', '綁定 d203 0912345678', 't5')
ok('bind -> success reply with balance', sent[-1][:2] == ('reply', 't5') and '綁定成功' in sent[-1][2][0]
   and '150' in sent[-1][2][0], sent[-1])
ok('bind stored on both sides', bot_db.get_room('U1') == 'D203' and SA_meter.get_phone('D203') == '0912345678')

line_says('U1', '查詢', 't6')
ok('query -> balance reply', sent[-1][:2] == ('reply', 't6') and '儲值餘額：150 元' in sent[-1][2][0]
   and '⚠️' not in sent[-1][2][0], sent[-1])

line_says('U2', '綁定 D203 0912345678', 't7')
ok('roommate binds the same room', set(bot_db.users_in_room('D203')) == {'U1', 'U2'})

ok('privacy: LINE user ids never cross IoTtalk', not any('U1' in c or 'U2' in c for c in crossed), crossed)
ok('privacy: phone crosses only in bind commands',
   all('"type":"bind"' in c and '"ok"' not in c for c in crossed if '0912345678' in c), crossed)
ok('privacy: student name never crosses IoTtalk', not any('\\u738b' in c or '王' in c for c in crossed))

# Less than a day of records: Group 1's rule uses the fixed thresholds, 100 (level 1) and 50 (level 2).
out = scheduled_update(D203=120.0)
ok('low balance: above 100 with no history -> no push', out == [], out)
out = scheduled_update(D203=90.0)
ok('low balance: level 1 -> both roommates get 記得加值',
   sorted(m[1] for m in out) == ['U1', 'U2'] and all(m[0] == 'push' and m[2] == ['⚠️ D203 電費剩 90 元，記得加值'] for m in out), out)
out = scheduled_update(D203=80.0)
ok('low balance: same level -> no repeated push', out == [], out)
out = scheduled_update(D203=45.0)
ok('low balance: worse (level 2) -> push again with 請快加值', len(out) == 2 and '請快加值' in out[0][2][0], out)
out = scheduled_update(D203=500.0)
ok('low balance: recharge -> no push, level back to 0', out == [] and bot_db.get_alert_level('D203') == 0, out)
out = scheduled_update(D203=99.0)
ok('low balance: drops again after recharge -> push again', len(out) == 2 and '電費剩 99 元' in out[0][2][0], out)
line_says('U1', '查詢', 't7b')
ok('low balance: query reply carries the warning', '⚠️ 電費剩 99 元，記得加值' in sent[-1][2][0], sent[-1])

now = time.time()
with bot_db._db() as conn:     # Z999 used 20 元 a day over the last 6 days
    conn.executemany('INSERT INTO usage_records (room, timestamp, balance) VALUES (?, ?, ?)',
                     [('Z999', time.strftime(bot_db.TIME_FMT, time.localtime(now - d * 86400)), 200 + 20 * d) for d in range(6, 0, -1)])
levels = [power_alert.assess('Z999', b) for b in (150, 135, 60)]
ok('low balance: 20 元 a day -> 7 days = 140 元; 150 fine, 135 level 1, 60 (under half) level 2',
   [lv for lv, _ in levels] == [0, 1, 2] and '最近平均一天用 20 元，大約還能用 6 天' in levels[1][1], levels)

line_says('U1', '圖表', 't8')
kind, token, items = sent[-1]
ok('chart -> text + drawn chart', kind == 'reply' and len(items) == 2 and '目前餘額：99 元' in items[0]
   and items[1] == 'D203 過去 24 小時餘額圖表', sent[-1])
ok('chart: 24h usage counts drops only (recharge ignored)', '用掉約 506.0 元' in items[0], items[0])  # 150→120→90→80→45 (105) + 500→99 (401)
ok('fresh data -> no stale warning', '資料只到' not in items[0], items[0])
ok('data older than two updates -> stale warning', '資料只到 11/25 22:00' in linebot_app.stale_note('2026-11-25 22:00:00'))
os.makedirs(config.CHART_DIR, exist_ok=True)
open(os.path.join(config.CHART_DIR, 'old.png'), 'wb').close()
r = client.get('/charts/old.png')
ok('chart images sent earlier are still served', r.status_code == 200 and r.mimetype == 'image/png', (r.status_code, r.mimetype))
leaks = ['/charts/../bot.db', '/charts/%2e%2e/bot.db', '/charts/..%2fmeter.db', '/data/bot.db', '/bot.db']
ok('databases next to the charts folder are not served',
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

class FakeLink:
    calls = []
    def power(self, balance, rows):
        self.calls.append((balance, len(rows)))
power_alert.start()
ok('power light: POWER_LIGHT_ROOM empty -> DormLink not started', power_alert.link is None)
power_alert.link, config.POWER_LIGHT_ROOM = FakeLink(), 'D203'
scheduled_update(D203=98.0)
power_alert.assess('Z999', 100)
ok('power light: only POWER_LIGHT_ROOM goes to the alarm station, with its 7-day records',
   FakeLink.calls == [(98.0, len(bot_db.get_records('D203', 24 * 7)))], FakeLink.calls)
power_alert.link, config.POWER_LIGHT_ROOM = None, ''

n = len(sent)
linebot_app.daily_report()
out = since(n)
ok('daily report -> push text + chart to each user',
   sorted(m[1] for m in out) == ['U1', 'U2'] and all(m[0] == 'push' and '[每日報表]' in m[2][0] and len(m[2]) == 2 for m in out), out)

config.METER_TIMEOUT = 0
line_says('U1', '查詢', 't9', deliver=False)
linebot_app.expire_pending()
ok('DormMeter silent -> timeout reply', sent[-1] == ('reply', 't9', ['電表裝置暫時沒有回應，請稍後再試。']), sent[-1])
n = len(sent)
iottalk()
ok('late answer after timeout is dropped', since(n) == [], since(n))
config.METER_TIMEOUT = 20

linebot_app.REPLY_TOKEN_TTL = 0
line_says('U1', '查詢', 't10')
ok('stale reply token -> answered by push', sent[-1][:2] == ('push', 'U1') and '儲值餘額' in sent[-1][2][0], sent[-1])
linebot_app.REPLY_TOKEN_TTL = 50

n = len(crossed)
SA_linebot.Msg_O(['hello from another device'])
SA_linebot.Msg_O(['{"type":"query","room":"D203","ok":true}'])   # malformed: no balance
SA_meter.Query_O(['not json'])
ok('foreign / malformed samples are ignored without crashing', SA_meter.jobs.empty() and len(crossed) == n)

line_says('U2', '解除綁定', 't11')
iottalk()
ok('unbind with a roommate left -> meter keeps the room',
   bot_db.get_room('U2') is None and SA_meter.get_phone('D203') == '0912345678', sent[-1])
line_says('U1', '綁定 B106 0911111111', 't12')
ok('rebinding to another room -> old room forgotten by the meter',
   bot_db.get_room('U1') == 'B106' and SA_meter.get_phone('D203') is None and SA_meter.get_phone('B106'), sent[-1])
line_says('U1', '解除綁定', 't13')
iottalk()
ok('last user unbinds -> meter forgets the phone', SA_meter.get_phone('B106') is None and SA_meter.all_rooms() == [])

print(f'\nAll {passed} checks passed.  (temp data in {TMP})')
