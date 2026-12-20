"""Meter side of DormBot: remembers each room's phone, reads balances from the school system and polls every bound room.

All reads go through one worker thread, so the school server sees at most one request at a time.
Results come back through callbacks:
    submit('bind' | 'query', room, phone=None, on_done=callback)   -> callback(result) for that request
    start(on_update)                                                 -> on_update(result) every METER_POLL_MINUTES
A result looks like {'type': 'query', 'room': 'D203', 'ok': True, 'balance': 812.5, 'time': '2026/12/20 15:00'}
or, on failure, {'type': ..., 'room': ..., 'ok': False, 'error': '查無資料，請確認房號與電話是否正確'}.
"""
import logging
import queue
import sqlite3
import threading

from apscheduler.schedulers.background import BackgroundScheduler

from common import config
from meter.checkDorm import query_dorm

log = logging.getLogger('meter')
jobs = queue.Queue()        # (kind, room, phone, callback)

# ---------- room -> phone ----------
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

def forget(room):
    """Delete the room's phone; called when nobody is bound to the room any more."""
    with _db() as conn:
        conn.execute('DELETE FROM rooms WHERE room = ?', (room,))
    log.info(f'Removed room {room}')

def all_rooms():
    with _db() as conn:
        return [r[0] for r in conn.execute('SELECT room FROM rooms ORDER BY room')]

# ---------- reading the school system ----------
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

def handle(kind, room, phone=None):
    """Run one bind / query / update and return its result."""
    if kind == 'bind':
        result = crawl(room, phone)
        if result['ok']:
            save_room(room, phone)      # only a phone that the school system accepted is kept
            log.info(f'Bound room {room}')
    else:
        phone = get_phone(room)
        result = crawl(room, phone) if phone else {'ok': False, 'error': '找不到這個房號的電話，請重新綁定'}
    return {'type': kind, 'room': room, **result}

def submit(kind, room, phone=None, on_done=None):
    jobs.put((kind, room, phone, on_done))

def run_next(block=True):
    """Handle one queued job; returns False when the queue is empty (block=False)."""
    try:
        kind, room, phone, on_done = jobs.get(block=block)
    except queue.Empty:
        return False
    try:
        result = handle(kind, room, phone)
    except Exception:
        log.exception(f'{kind} for {room} failed')
        result = {'type': kind, 'room': room, 'ok': False, 'error': '查詢時發生錯誤，請稍後再試'}
    if on_done:
        try:
            on_done(result)
        except Exception:
            log.exception(f'Handling the {kind} result for {room} failed')
    return True

def _worker():
    while True:
        run_next()

def schedule_updates(on_update):
    rooms = all_rooms()
    log.info(f'Scheduled update for {len(rooms)} room(s)')
    for room in rooms:
        submit('update', room, on_done=on_update)

def start(on_update):
    """Start the worker thread and the poller; on_update gets every scheduled result."""
    threading.Thread(target=_worker, daemon=True, name='meter').start()
    scheduler = BackgroundScheduler(timezone='Asia/Taipei')
    scheduler.add_job(schedule_updates, 'cron', minute=f'*/{config.METER_POLL_MINUTES}', args=[on_update])
    scheduler.start()
    log.info(f'Polling {len(all_rooms())} bound room(s) every {config.METER_POLL_MINUTES} minutes')
