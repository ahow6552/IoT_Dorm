"""Find or add the ngrok tunnel for the LINE bot on the ngrok agent that is already running.

    python -m bot.tunnel      # (from the DormBot folder) prints the webhook URL to paste into LINE Developers

Adding a tunnel through the agent API leaves the agent's other tunnels (and their URLs) untouched.
"""
import sys

import requests

from common import config

AGENT_API = 'http://127.0.0.1:4040/api/tunnels'


def _tunnels():
    return requests.get(AGENT_API, timeout=2).json().get('tunnels', [])


def public_url(port=config.BOT_PORT):
    """HTTPS URL of the tunnel that forwards to `port`, or None."""
    if config.PUBLIC_URL:
        return config.PUBLIC_URL.rstrip('/')
    try:
        tunnels = _tunnels()
    except Exception:
        return None
    for t in tunnels:
        addr = str(t.get('config', {}).get('addr', '')).rstrip('/')
        if t.get('public_url', '').startswith('https://') and (addr == str(port) or addr.endswith(f':{port}')):
            return t['public_url']
    return None


def open_tunnel(port=config.BOT_PORT):
    url = public_url(port)
    if url:
        return url
    r = requests.post(AGENT_API, json={'name': f'dormbot-{port}', 'proto': 'http', 'addr': str(port)}, timeout=15)
    if r.status_code >= 300:
        raise RuntimeError(f'ngrok refused the tunnel ({r.status_code}): {r.text}')
    return r.json()['public_url']


if __name__ == '__main__':
    try:
        _tunnels()
    except Exception:
        sys.exit(f'No ngrok agent answering at {AGENT_API}. Start one with:  ngrok http {config.BOT_PORT}')
    try:
        url = open_tunnel()
    except RuntimeError as e:
        sys.exit(str(e))
    print(f'Public URL : {url}')
    print(f'Webhook URL: {url}/callback   <- paste this into LINE Developers > Messaging API > Webhook URL')
