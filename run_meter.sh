#!/bin/bash
# DormMeter DA (IoTtalk model: DormMeter, IDF Balance-I / ODF Query-O)
cd "$(dirname "$0")" && exec ./venv/bin/python DAI.py SA_meter
