"""Settings, read from .env (see .env.example)."""
import logging
import os

from dotenv import load_dotenv

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # the DormBot folder
load_dotenv(os.path.join(BASE_DIR, '.env'))
os.makedirs(os.path.join(BASE_DIR, 'data'), exist_ok=True)   # databases and logs; not in git

logging.basicConfig(level=logging.INFO, format='[%(asctime)s] %(name)s %(levelname)s: %(message)s',
                    datefmt='%Y-%m-%d %H:%M:%S')


def _get(name, default=None):
    value = os.getenv(name)
    return value if value not in (None, '') else default


def _path(name, default):
    return os.path.join(BASE_DIR, _get(name, default))   # an absolute path in .env is used as is


# ---- LINE ----
LINE_CHANNEL_SECRET = _get('LINE_CHANNEL_SECRET', '')
LINE_CHANNEL_ACCESS_TOKEN = _get('LINE_CHANNEL_ACCESS_TOKEN', '')
BOT_PORT = int(_get('BOT_PORT', 5002))
PUBLIC_URL = _get('PUBLIC_URL')                          # optional; otherwise read from the local ngrok agent

# ---- data ----
METER_DB = _path('METER_DB', 'data/meter.db')            # room -> phone
BOT_DB = _path('BOT_DB', 'data/bot.db')                  # LINE user -> room, balance history, alert state

# ---- behaviour ----
LOW_BALANCE = float(_get('LOW_BALANCE', 100))            # NTD
METER_POLL_MINUTES = int(_get('METER_POLL_MINUTES', 15))
DAILY_REPORT_TIME = _get('DAILY_REPORT_TIME', '20:00')   # HH:MM, Asia/Taipei
