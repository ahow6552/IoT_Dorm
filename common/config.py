"""Shared settings for both DAs. Values come from .env (see .env.example)."""
import logging
import os
import uuid

from dotenv import load_dotenv

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # the DormBot folder
load_dotenv(os.path.join(BASE_DIR, '.env'))
os.makedirs(os.path.join(BASE_DIR, 'data'), exist_ok=True)   # databases and charts; not in git

logging.basicConfig(level=logging.INFO, format='[%(asctime)s] %(name)s %(levelname)s: %(message)s',
                    datefmt='%Y-%m-%d %H:%M:%S')


def _get(name, default=None):
    value = os.getenv(name)
    return value if value not in (None, '') else default


def _path(name, default):
    return os.path.join(BASE_DIR, _get(name, default))


def _stable_id(role):
    # Both DAs run on the same machine, so the MAC-address default in DAI would collide.
    # A per-machine, per-role id keeps each device the same across restarts.
    return uuid.uuid5(uuid.NAMESPACE_DNS, f'{uuid.getnode():012x}.{role}.dormbot').hex


# ---- IoTtalk ----
IOTTALK_SERVER = _get('IOTTALK_SERVER', 'https://class.iottalk.tw')
MQTT_BROKER = _get('MQTT_BROKER', 'iot.iottalk.tw')
if MQTT_BROKER.lower() == 'none':
    MQTT_BROKER = None                      # None = HTTP push/pull instead of MQTT
MQTT_PORT = int(_get('MQTT_PORT', 1883))
MQTT_USER = _get('MQTT_USER', 'iottalk')
MQTT_PW = _get('MQTT_PW', 'iottalk2023')
EXEC_INTERVAL = float(_get('EXEC_INTERVAL', 0.2))   # seconds between IDF polls

METER_DEVICE_ID = _get('METER_DEVICE_ID') or _stable_id('DormMeter')
METER_DEVICE_NAME = _get('METER_DEVICE_NAME', 'DormMeter')
BOT_DEVICE_ID = _get('BOT_DEVICE_ID') or _stable_id('DormLineBot')
BOT_DEVICE_NAME = _get('BOT_DEVICE_NAME', 'DormLineBot')

# ---- DormMeter ----
METER_DB = _path('METER_DB', 'data/meter.db')         # room -> phone (phones stay on this side)
METER_POLL_MINUTES = int(_get('METER_POLL_MINUTES', 15))

# ---- LINE bot ----
LINE_CHANNEL_SECRET = _get('LINE_CHANNEL_SECRET', '')
LINE_CHANNEL_ACCESS_TOKEN = _get('LINE_CHANNEL_ACCESS_TOKEN', '')
BOT_PORT = int(_get('BOT_PORT', 5002))
PUBLIC_URL = _get('PUBLIC_URL')                         # optional; otherwise read from the local ngrok agent
BOT_DB = _path('BOT_DB', 'data/bot.db')
CHART_DIR = _path('CHART_DIR', 'data/charts')
POWER_LIGHT_ROOM = (_get('POWER_LIGHT_ROOM') or '').upper()   # room shown on Group 1's alarm station; empty = off
DAILY_REPORT_TIME = _get('DAILY_REPORT_TIME', '20:00')  # HH:MM, Asia/Taipei
METER_TIMEOUT = float(_get('METER_TIMEOUT', 20))        # seconds to wait for DormMeter before giving up
