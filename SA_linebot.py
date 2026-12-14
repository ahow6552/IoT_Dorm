"""DormLineBot DA: the LINE bot as an IoTtalk device (course LineBot model).

Run with:  python DAI.py SA_linebot
    IDF Msg-I : commands from LINE users   -> IoTtalk -> DormMeter.Query-O
    ODF Msg-O : DormMeter results/updates  <- IoTtalk <- DormMeter.Balance-I
"""
import logging
import sys

from common import config, protocol

if not (config.LINE_CHANNEL_SECRET and config.LINE_CHANNEL_ACCESS_TOKEN):
    sys.exit('LINE_CHANNEL_SECRET / LINE_CHANNEL_ACCESS_TOKEN missing: copy .env.example to .env and fill them in.')

from bot import linebot_app

ServerURL = config.IOTTALK_SERVER
MQTT_broker = config.MQTT_BROKER
MQTT_port = config.MQTT_PORT
MQTT_encryption = False
MQTT_User = config.MQTT_USER
MQTT_PW = config.MQTT_PW

device_model = 'LineBot'
IDF_list = ['Msg-I']
ODF_list = ['Msg-O']
device_id = config.BOT_DEVICE_ID
device_name = config.BOT_DEVICE_NAME
exec_interval = config.EXEC_INTERVAL

log = logging.getLogger('DormLineBot')

def Msg_I():
    return linebot_app.next_outgoing()

def Msg_O(data: list):
    # Runs inside the MQTT loop: an exception here would stop DAI, so never let one escape.
    try:
        linebot_app.handle_iottalk(protocol.decode(data))
    except Exception:
        log.exception(f'Failed to handle Msg-O sample {data!r}')

def on_register(r):
    print(f'Device name: {r["d_name"]}  (model: {device_model}, id: {device_id})')
    linebot_app.run()   # Flask webhook server; blocks this thread
