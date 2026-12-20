"""DormBot's LINE side: webhook, commands, replies/pushes, charts and the daily report.

Balances come from meter.service in the same process: commands go in with meter.submit(), and results come
back through on_answer() (a user's bind / query) and on_update() (the scheduled polls).
"""
import logging
import re
import time
from datetime import datetime

from apscheduler.schedulers.background import BackgroundScheduler
from flask import Flask, abort, request
from linebot.v3 import WebhookHandler
from linebot.v3.exceptions import InvalidSignatureError
from linebot.v3.messaging import (ApiClient, Configuration, MessagingApi, PushMessageRequest, ReplyMessageRequest,
                                  ShowLoadingAnimationRequest, TextMessage)
from linebot.v3.webhooks import FollowEvent, MessageEvent, TextMessageContent

from bot import bot_db, flex_chart, tunnel
from common import config
from meter import service as meter

log = logging.getLogger('DormBot')
app = Flask(__name__, static_folder=None)
handler = WebhookHandler(config.LINE_CHANNEL_SECRET)
configuration = Configuration(access_token=config.LINE_CHANNEL_ACCESS_TOKEN)

ROOM_RE = re.compile(r'^[A-Za-z]\d{3,4}$')
PHONE_RE = re.compile(r'^\d{8,10}$')
REPLY_TOKEN_TTL = 50        # seconds; later answers go out as push messages instead of replies
HELP = ('宿舍電費小幫手 ⚡\n'
        '・綁定 <房號> <電話>　例如：綁定 D203 0912345678\n'
        '・查詢　目前儲值餘額\n'
        '・圖表　過去 24 小時的餘額變化\n'
        '・解除綁定　刪除你的綁定資料\n'
        '餘額偏低時會主動通知你。')

# ---------- LINE messaging ----------
def _as_messages(messages):
    return [TextMessage(text=messages)] if isinstance(messages, str) else messages

def _reply(token, messages):
    with ApiClient(configuration) as client:
        MessagingApi(client).reply_message(ReplyMessageRequest(reply_token=token, messages=messages))

def _push(user, messages):
    with ApiClient(configuration) as client:
        MessagingApi(client).push_message(PushMessageRequest(to=user, messages=messages))

def _show_loading(user):
    with ApiClient(configuration) as client:
        MessagingApi(client).show_loading_animation(ShowLoadingAnimationRequest(chatId=user, loadingSeconds=20))

def reply(token, messages):
    try:
        _reply(token, _as_messages(messages))
    except Exception as e:
        log.error(f'Reply failed: {e}')

def push(user, messages):
    try:
        _push(user, _as_messages(messages))
    except Exception as e:
        log.error(f'Push to {user} failed: {e}')

def answer(p, messages):
    """Answer a pending request: a free reply while the token is fresh, a push otherwise."""
    if time.monotonic() - p['time'] < REPLY_TOKEN_TTL:
        try:
            _reply(p['token'], _as_messages(messages))
            return
        except Exception as e:
            log.warning(f'Reply failed ({e}); sending as push')
    push(p['user'], messages)

# ---------- requests to the meter ----------
def ask_meter(kind, user, token, room, phone=None):
    asked = time.monotonic()
    meter.submit(kind, room, phone, on_done=lambda result: on_answer(result, user, token, asked))
    try:
        _show_loading(user)   # "typing" dots while the school system is read
    except Exception as e:
        log.debug(f'Loading animation failed: {e}')

def is_low(balance):
    return balance < config.LOW_BALANCE

def on_answer(result, user, token, asked):
    """Result of a user's bind / query."""
    p, room = {'user': user, 'token': token, 'time': asked}, result['room']
    if not result['ok']:
        action = '綁定' if result['type'] == 'bind' else '查詢'
        answer(p, f'{action}失敗：{result["error"]}')
        return
    bot_db.record_usage(room, result['balance'])
    if result['type'] == 'bind':
        old_room = bot_db.get_room(user)
        bot_db.upsert_user(user, room)
        if old_room and old_room != room and not bot_db.users_in_room(old_room):
            meter.forget(old_room)
        text = f'綁定成功！\n房號：{room}\n目前餘額：{result["balance"]:g} 元'
    else:
        text = f'房號：{room}\n儲值餘額：{result["balance"]:g} 元\n查詢時間：{result.get("time", "")}'
    if is_low(result['balance']):
        text += '\n⚠️ 餘額偏低，記得儲值！'
    answer(p, text)

def on_update(result):
    """Result of a scheduled poll."""
    room = result['room']
    if not result['ok']:
        log.error(f'Scheduled update for {room} failed: {result["error"]}')
        return
    bot_db.record_usage(room, result['balance'])
    check_low_balance(room, result['balance'])

def check_low_balance(room, balance):
    low, alerted = is_low(balance), bot_db.get_alerted(room)
    if low and not alerted:
        for user in bot_db.users_in_room(room):
            push(user, f'⚠️ {room} 電費餘額只剩 {balance:g} 元，記得儲值！')
        bot_db.set_alerted(room, True)
    elif not low and alerted:
        bot_db.set_alerted(room, False)     # recharged: warn again next time it drops

# ---------- charts ----------
def stale_note(timestamp):
    """Warning line when the newest record is older than two meter updates, else an empty string."""
    last = datetime.strptime(timestamp, bot_db.TIME_FMT).replace(tzinfo=bot_db.TW)
    if (datetime.now(bot_db.TW) - last).total_seconds() <= 2 * config.METER_POLL_MINUTES * 60:
        return ''
    log.error(f'Newest record is from {timestamp}: is the school system reachable? Look for "Query for" errors in this log.')
    return f'\n⚠️ 資料只到 {last:%m/%d %H:%M}，之後沒有讀到新的餘額。'

def chart_messages(room, header=''):
    """Summary text + 24 h chart for a room, or None when there are no records yet."""
    records = bot_db.get_records(room, 24)
    if not records:
        return None
    used = sum(max(0.0, a[1] - b[1]) for a, b in zip(records, records[1:]))
    text = f'{header}{room} 目前餘額：{records[-1][1]:g} 元\n過去 24 小時用掉約 {used:.1f} 元' + stale_note(records[-1][0])
    return [TextMessage(text=text), flex_chart.balance_chart(room, records, bot_db.TIME_FMT)]

def daily_report():
    users = bot_db.all_users()
    log.info(f'Daily report for {len(users)} user(s)')
    per_room = {}
    for user, room in users:
        if room not in per_room:
            per_room[room] = chart_messages(room, header='[每日報表]\n')
        if per_room[room]:
            push(user, per_room[room])

# ---------- LINE webhook ----------
def unbind(user, token, room):
    bot_db.delete_user(user)
    if not bot_db.users_in_room(room):
        meter.forget(room)      # nobody left in the room: forget its phone
    reply(token, f'已解除綁定 {room}。')

@handler.add(FollowEvent)
def on_follow(event):
    reply(event.reply_token, HELP)

@handler.add(MessageEvent, message=TextMessageContent)
def on_text(event):
    user, token = event.source.user_id, event.reply_token
    if not user:
        return
    parts = event.message.text.strip().split()
    cmd = parts[0] if parts else ''
    if cmd == '綁定':
        if len(parts) != 3 or not ROOM_RE.match(parts[1]) or not PHONE_RE.match(parts[2]):
            reply(token, '格式：綁定 <房號> <電話>\n例如：綁定 D203 0912345678')
            return
        ask_meter('bind', user, token, parts[1].upper(), phone=parts[2])
    elif cmd in ('查詢', '圖表', '解除綁定'):
        room = bot_db.get_room(user)
        if not room:
            reply(token, '你還沒有綁定房間，請先輸入：綁定 <房號> <電話>')
        elif cmd == '查詢':
            ask_meter('query', user, token, room)
        elif cmd == '圖表':
            reply(token, chart_messages(room) or
                  f'{room} 還沒有紀錄，電表每 {config.METER_POLL_MINUTES} 分鐘更新一次，請稍後再試。')
        else:
            unbind(user, token, room)
    else:
        reply(token, HELP)

@app.route('/')
def home():
    return 'DormBot is running.'

@app.route('/callback', methods=['POST'])
def callback():
    signature = request.headers.get('X-Line-Signature')
    if not signature:
        abort(400)
    try:
        handler.handle(request.get_data(as_text=True), signature)
    except InvalidSignatureError:
        log.error('Invalid LINE signature: check LINE_CHANNEL_SECRET in .env')
        abort(400)
    return 'OK'

def run():
    meter.start(on_update)
    hour, minute = map(int, config.DAILY_REPORT_TIME.split(':'))
    scheduler = BackgroundScheduler(timezone='Asia/Taipei')
    scheduler.add_job(daily_report, 'cron', hour=hour, minute=minute)
    scheduler.start()
    url = tunnel.public_url()
    print(f'LINE webhook URL: {url}/callback' if url else
          f'No public URL for port {config.BOT_PORT} yet: run "./venv/bin/python -m bot.tunnel".', flush=True)
    app.run('127.0.0.1', port=config.BOT_PORT, threaded=True, use_reloader=False)
