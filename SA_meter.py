"""DormMeter DA: a virtual sensor that reads dorm electricity balances for IoTtalk.

Run with:  python DAI.py SA_meter
    IDF Balance-I : results and scheduled updates   -> IoTtalk -> DormLineBot.Msg-O
    ODF Query-O   : bind / query / unbind commands   <- IoTtalk <- DormLineBot.Msg-I
Phone numbers are kept only in this DA's database (config.METER_DB).
"""
import logging
import queue
import sqlite3
import threading

from apscheduler.schedulers.background import BackgroundScheduler

from common import config, protocol
from meter.checkDorm import query_dorm

ServerURL = config.IOTTALK_SERVER
MQTT_broker = config.MQTT_BROKER
MQTT_port = config.MQTT_PORT
MQTT_encryption = False
MQTT_User = config.MQTT_USER
MQTT_PW = config.MQTT_PW

device_model = 'DormMeter'
IDF_list = ['Balance-I']
ODF_list = ['Query-O']
device_id = config.METER_DEVICE_ID
device_name = config.METER_DEVICE_NAME
exec_interval = config.EXEC_INTERVAL

log = logging.getLogger('DormMeter')

# ---------- room -> phone store ----------
def _db():
    conn = sqlite3.connect(config.METER_DB)
    conn.execute('CREATE TABLE IF NOT EXISTS rooms (room TEXT PRIMARY KEY, phone TEXT NOT NULL)')
    return conn

def save_room(room, phone):
    with _db() as conn:
        conn.execute('INSERT INTO rooms (room, phone) VALUES (?, ?) '
                     'ON CONFLICT(room) DO UPDATE SET phone = excluded.phone', (room, phone))

def get_phone(room):
    with _db() as conn:
        row = conn.execute('SELECT phone FROM rooms WHERE room = ?', (room,)).fetchone()
    return row[0] if row else None

def delete_room(room):
    with _db() as conn:
        conn.execute('DELETE FROM rooms WHERE room = ?', (room,))

def all_rooms():
    with _db() as conn:
        return [r[0] for r in conn.execute('SELECT room FROM rooms ORDER BY room')]

# ---------- IoTtalk device features ----------
outbox = queue.Queue()   # JSON strings waiting to go out on Balance-I (one per exec_interval)
jobs = queue.Queue()     # commands handled one at a time, so the school server sees at most one request at once

def Balance_I():
    try:
        return outbox.get_nowait()
    except queue.Empty:
        return None

def Query_O(data: list):
    msg = protocol.decode(data)
    if msg is None:
        log.warning(f'Ignored a Query-O sample that is not one of our JSON commands: {data!r}')
        return
    jobs.put(msg)   # crawling can take seconds; keep the MQTT thread free

# ---------- command handling ----------
def crawl(room, phone):
    res = query_dorm(room, phone)
    if not res['success']:
        log.error(f'Query for {room} failed: {res["error"]}')
        if 'Cannot find input' in res['error']:
            return {'ok': False, 'error': '查無資料，請確認房號與電話是否正確'}
        return {'ok': False, 'error': '宿舍電費系統暫時無法連線，請稍後再試'}
    try:
        balance = float(res['balance'].replace(',', ''))
    except ValueError:
        log.error(f'Unexpected balance for {room}: {res["balance"]!r}')
        return {'ok': False, 'error': '查無資料，請確認房號與電話是否正確'}
    return {'ok': True, 'balance': balance, 'time': res['query_time']}

def handle(msg):
    kind, room = msg.get('type'), msg.get('room')
    if not room:
        return
    if kind == 'unbind':
        delete_room(room)
        log.info(f'Removed room {room}')
        return
    if kind == 'bind':
        phone = msg.get('phone')
        result = crawl(room, phone) if phone else {'ok': False, 'error': '缺少電話'}
        if result['ok']:
            save_room(room, phone)
            log.info(f'Bound room {room}')
    elif kind in ('query', 'update'):
        phone = get_phone(room)
        result = crawl(room, phone) if phone else {'ok': False, 'error': '電表端沒有這個房號的資料，請重新綁定'}
    else:
        log.warning(f'Unknown command type: {kind!r}')
        return
    reply = {'type': kind, 'room': room, **result}
    if msg.get('req'):
        reply['req'] = msg['req']
    outbox.put(protocol.encode(reply))

def worker():
    while True:
        msg = jobs.get()
        try:
            handle(msg)
        except Exception:
            log.exception(f'Failed to handle {msg!r}')

def schedule_updates():
    rooms = all_rooms()
    log.info(f'Scheduled update for {len(rooms)} room(s)')
    for room in rooms:
        jobs.put({'type': 'update', 'room': room})

def on_register(r):
    print(f'Device name: {r["d_name"]}  (model: {device_model}, id: {device_id})')
    threading.Thread(target=worker, daemon=True).start()
    scheduler = BackgroundScheduler(timezone='Asia/Taipei')
    scheduler.add_job(schedule_updates, 'cron', minute=f'*/{config.METER_POLL_MINUTES}')
    scheduler.start()
    print(f'Polling {len(all_rooms())} bound room(s) every {config.METER_POLL_MINUTES} minutes.')
