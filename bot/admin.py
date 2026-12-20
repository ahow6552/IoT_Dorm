"""Checks used by deploy.sh; they can also be run by hand.

    ./venv/bin/python -m bot.admin status        newest balance per room, then the webhook check
    ./venv/bin/python -m bot.admin webhook       does LINE call our current public URL?
    ./venv/bin/python -m bot.admin set-webhook   point LINE at our current public URL and send a test call
Exit code 0 means everything checked is fine.
"""
import logging
import sys
from datetime import datetime

from linebot.v3.messaging import (ApiClient, Configuration, MessagingApi, SetWebhookEndpointRequest,
                                  TestWebhookEndpointRequest)

from bot import bot_db, tunnel
from common import config

logging.getLogger().setLevel(logging.WARNING)


def balances():
    """Print the newest balance of every bound room; False when one of them has not been updated for a while."""
    with bot_db._db() as conn:
        rows = conn.execute('SELECT u.room, MAX(r.timestamp), '
                            '(SELECT balance FROM usage_records WHERE room = u.room ORDER BY timestamp DESC LIMIT 1) '
                            'FROM (SELECT DISTINCT room FROM users) u LEFT JOIN usage_records r ON r.room = u.room '
                            'GROUP BY u.room ORDER BY u.room').fetchall()
    if not rows:
        print('還沒有人綁定房間（在 LINE 傳「綁定 <房號> <電話>」）')
        return True
    fresh = True
    for room, timestamp, balance in rows:
        if timestamp is None:
            print(f'{room}：還沒有紀錄')
            continue
        last = datetime.strptime(timestamp, bot_db.TIME_FMT).replace(tzinfo=bot_db.TW)
        minutes = (datetime.now(bot_db.TW) - last).total_seconds() / 60
        note = ''
        if minutes > 2 * config.METER_POLL_MINUTES:
            fresh = False
            note = f'　⚠️ 已經 {minutes / 60:.1f} 小時沒有新資料（bot 沒在跑，或學校系統連不上：看 ./deploy.sh logs）'
        print(f'{room}：{balance:g} 元（{last:%m/%d %H:%M}）{note}')
    return fresh


def webhook(set_it=False):
    """Compare (or set) the channel's webhook URL with our public URL."""
    url = tunnel.public_url()
    if not url:
        print(f'公開網址：找不到。ngrok 沒有轉到 port {config.BOT_PORT} 的 tunnel（./deploy.sh start 會自動處理），'
              '或在 .env 設定 PUBLIC_URL')
        return False
    callback = f'{url}/callback'
    try:
        with ApiClient(Configuration(access_token=config.LINE_CHANNEL_ACCESS_TOKEN)) as client:
            api = MessagingApi(client)
            name = api.get_bot_info().display_name
            if set_it:
                api.set_webhook_endpoint(SetWebhookEndpointRequest(endpoint=callback))
            current = api.get_webhook_endpoint()
            test = api.test_webhook_endpoint(TestWebhookEndpointRequest()) if set_it else None
    except Exception as e:
        status = getattr(e, 'status', None)
        if status == 401:
            print('LINE：access token 無效，請檢查 .env 的 LINE_CHANNEL_ACCESS_TOKEN')
        else:
            print(f'LINE：連不上 LINE API（{status or e}）')
        return False
    print(f'LINE bot：{name}')
    print(f'公開網址：{url}')
    if current.endpoint != callback:
        print(f'LINE webhook：{current.endpoint or "（沒有設定）"}　❌ 不是目前的網址，執行 ./deploy.sh webhook 更新')
        return False
    print(f'LINE webhook：{current.endpoint}　✅' + ('' if current.active else '　⚠️ 但 Use webhook 沒有打開（LINE Developers 後台）'))
    if test is not None:
        print('LINE 測試呼叫：' + ('✅ 成功' if test.success else
                                   f'❌ 失敗（{test.status_code} {test.reason}），bot 有在跑嗎？看 ./deploy.sh status'))
        return bool(test.success and current.active)
    return bool(current.active)


if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else 'status'
    if cmd == 'status':
        good = balances()
        good = webhook() and good
    elif cmd in ('webhook', 'set-webhook'):
        good = webhook(set_it=cmd == 'set-webhook')
    else:
        sys.exit(__doc__)
    sys.exit(0 if good else 1)
