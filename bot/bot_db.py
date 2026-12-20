"""SQLite store for the LINE bot DA: LINE user -> room, balance history, low-balance alert state."""
import sqlite3
from datetime import datetime, timedelta, timezone

from common import config

TW = timezone(timedelta(hours=8))
TIME_FMT = '%Y-%m-%d %H:%M:%S'


def _db():
    conn = sqlite3.connect(config.BOT_DB)
    conn.executescript('''
        CREATE TABLE IF NOT EXISTS users (line_id TEXT PRIMARY KEY, room TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS usage_records (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            room TEXT NOT NULL, timestamp TEXT NOT NULL, balance REAL NOT NULL);
        CREATE INDEX IF NOT EXISTS idx_usage_room_time ON usage_records (room, timestamp);
        CREATE TABLE IF NOT EXISTS alerts (room TEXT PRIMARY KEY, alerted INTEGER NOT NULL);
    ''')
    return conn


# ---------- users ----------
def upsert_user(line_id, room):
    with _db() as conn:
        conn.execute('INSERT INTO users (line_id, room) VALUES (?, ?) '
                     'ON CONFLICT(line_id) DO UPDATE SET room = excluded.room', (line_id, room))

def get_room(line_id):
    with _db() as conn:
        row = conn.execute('SELECT room FROM users WHERE line_id = ?', (line_id,)).fetchone()
    return row[0] if row else None

def delete_user(line_id):
    with _db() as conn:
        conn.execute('DELETE FROM users WHERE line_id = ?', (line_id,))

def users_in_room(room):
    with _db() as conn:
        return [r[0] for r in conn.execute('SELECT line_id FROM users WHERE room = ?', (room,))]

def all_users():
    with _db() as conn:
        return conn.execute('SELECT line_id, room FROM users').fetchall()


# ---------- balance history ----------
def record_usage(room, balance):
    with _db() as conn:
        conn.execute('INSERT INTO usage_records (room, timestamp, balance) VALUES (?, ?, ?)',
                     (room, datetime.now(TW).strftime(TIME_FMT), balance))

def get_records(room, hours=24):
    since = (datetime.now(TW) - timedelta(hours=hours)).strftime(TIME_FMT)
    with _db() as conn:
        return conn.execute('SELECT timestamp, balance FROM usage_records '
                            'WHERE room = ? AND timestamp >= ? ORDER BY timestamp', (room, since)).fetchall()


# ---------- low-balance level last notified (0/1/2, see bot/power_alert.py), so each level alerts once ----------
# The column is still called "alerted": it used to hold 0/1, which reads the same as levels 0/1.
def get_alert_level(room):
    with _db() as conn:
        row = conn.execute('SELECT alerted FROM alerts WHERE room = ?', (room,)).fetchone()
    return int(row[0]) if row else 0

def set_alert_level(room, level):
    with _db() as conn:
        conn.execute('INSERT INTO alerts (room, alerted) VALUES (?, ?) '
                     'ON CONFLICT(room) DO UPDATE SET alerted = excluded.alerted', (room, int(level)))
