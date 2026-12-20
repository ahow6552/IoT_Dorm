"""DormBot (standalone): the LINE bot and the meter reader in one process, without IoTtalk.

    ./venv/bin/python app.py        (./deploy.sh start runs this in tmux)
"""
import sys

from common import config

if not (config.LINE_CHANNEL_SECRET and config.LINE_CHANNEL_ACCESS_TOKEN):
    sys.exit('LINE_CHANNEL_SECRET / LINE_CHANNEL_ACCESS_TOKEN missing: fill them in .env (./deploy.sh setup creates it).')

from bot import linebot_app

if __name__ == '__main__':
    linebot_app.run()
