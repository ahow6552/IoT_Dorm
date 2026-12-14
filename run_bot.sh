#!/bin/bash
# DormLineBot DA (IoTtalk model: LineBot, IDF Msg-I / ODF Msg-O) + LINE webhook on BOT_PORT
cd "$(dirname "$0")" && exec ./venv/bin/python DAI.py SA_linebot
