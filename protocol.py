"""Messages between the two DAs travel through IoTtalk as one JSON string per sample.

Msg-I -> Query-O (commands to DormMeter)
    {"type": "bind",   "req": "a1b2c3d4", "room": "D203", "phone": "0912345678"}
    {"type": "query",  "req": "a1b2c3d4", "room": "D203"}
    {"type": "unbind", "room": "D203"}

Balance-I -> Msg-O (results back to the LINE bot)
    {"type": "bind" | "query", "req": "...", "room": "D203", "ok": true, "balance": 812.5, "time": "..."}
    {"type": "update", "room": "D203", "ok": true, "balance": 812.5, "time": "..."}   # scheduled
    on failure: {"ok": false, "error": "..."}
    the optional IoTtalk join function adds "low": true/false

LINE user ids never cross IoTtalk; the bot maps "req" back to the user locally.
"""
import json


def encode(msg: dict) -> str:
    return json.dumps(msg, separators=(',', ':'))


def decode(data):
    """Turn an ODF sample (DAI passes a list; data[0] is our string) into a dict, or None."""
    raw = data[0] if isinstance(data, (list, tuple)) and data else data
    if isinstance(raw, dict):
        return raw
    try:
        msg = json.loads(raw)
    except (TypeError, ValueError):
        return None
    return msg if isinstance(msg, dict) else None
