"""Low-balance rule from Group 1 (dormlink.py) and the alarm station's power light.

The rule, with D = average daily use over the last 7 days (stretches with a recharge are skipped):
    level 2  balance < 3.5 x D    less than half of 7 days left   -> 「請快加值！」
    level 1  balance <= 7 x D     less than 7 days left           -> 「記得加值」
    level 0  otherwise
With less than one day of records D is unknown, and the fixed thresholds 50 / 100 元 are used instead.

POWER_LIGHT_ROOM in .env picks the one room whose balance goes to the alarm station: the IoTtalk device
DormLink (feature PowerUse-I) in Group 1's Car_project.  Left empty, DormLink is not started.
"""
import logging
import os
import threading

import dormlink     # Group 1's file in the DormBot folder, used unchanged (with iot_device.py)

from bot import bot_db
from common import config

log = logging.getLogger('DormLineBot')
link = None     # dormlink.DormLink once start() has run with POWER_LIGHT_ROOM set


def start():
    """Start DormLink in the background when POWER_LIGHT_ROOM is set."""
    global link
    if not config.POWER_LIGHT_ROOM:
        return
    link = dormlink.DormLink(config.IOTTALK_SERVER, mac_file=os.path.join(config.BASE_DIR, 'data', '.mac_dormlink'))
    threading.Thread(target=link.start, daemon=True, name='DormLink').start()
    log.info(f'DormLink started: the balance of {config.POWER_LIGHT_ROOM} goes to the alarm station')


def assess(room, balance):
    """(level 0/1/2, text such as 「電費剩 90 元，記得加值」) for a room's new balance.

    For POWER_LIGHT_ROOM the balance also goes to the alarm station.  DormLink's own LINE text is not used:
    every room gets its text from here, so there is one notification, not two.
    """
    rows = bot_db.get_records(room, 24 * dormlink.DAYS)
    try:
        daily = dormlink.daily_use(rows)
    except Exception:
        log.exception(f'Could not work out the daily use of {room}; using the fixed thresholds')
        daily = 0.0
    if link and room == config.POWER_LIGHT_ROOM:
        link.power(balance, rows)
    return dormlink.power_level(balance, daily), dormlink.power_text(balance, daily)
