"""LINE side of DormLineBot: webhook, commands, replies/pushes and the daily report.

SA_linebot.py connects this module to IoTtalk:
    next_outgoing()  -> Msg-I  (commands for DormMeter)
    handle_iottalk() <- Msg-O  (results and updates from DormMeter)
"""
import glob
import logging
import os
import queue
import re
import threading
import time
import uuid

from apscheduler.schedulers.background import BackgroundScheduler
from flask import Flask, abort, request, send_from_directory
from linebot.v3 import WebhookHandler
from linebot.v3.exceptions import InvalidSignatureError
from linebot.v3.messaging import (ApiClient, Configuration, ImageMessage, MessagingApi, PushMessageRequest,
                                  ReplyMessageRequest, ShowLoadingAnimationRequest, TextMessage)
from linebot.v3.webhooks import FollowEvent, MessageEvent, TextMessageContent

from bot import bot_db, chart_generator, tunnel
from common import config, protocol

log = logging.getLogger('DormLineBot')
app = Flask(__name__, static_folder=None)
handler = WebhookHandler(config.LINE_CHANNEL_SECRET)
configuration = Configuration(access_token=config.LINE_CHANNEL_ACCESS_TOKEN)

ROOM_RE = re.compile(r'^[A-Za-z]\d{3,4}$')
PHONE_RE = re.compile(r'^\d{8,10}$')
REPLY_TOKEN_TTL = 50        # seconds; later answers go out as push messages instead of replies
CHART_KEEP_SECONDS = 7 * 86400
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

# ---------- requests to DormMeter through IoTtalk ----------
outgoing = queue.Queue()    # JSON strings waiting to go out on Msg-I
pending = {}                # req id -> {'type', 'user', 'token', 'room', 'time'}
pending_lock = threading.Lock()

def next_outgoing():
    try:
        return outgoing.get_nowait()
    except queue.Empty:
        return None

def send_to_meter(msg):
    outgoing.put(protocol.encode(msg))

def ask_meter(kind, user, token, room, **extra):
    req = uuid.uuid4().hex[:8]
    with pending_lock:
        pending[req] = {'type': kind, 'user': user, 'token': token, 'room': room, 'time': time.monotonic()}
    send_to_meter({'type': kind, 'req': req, 'room': room, **extra})
    try:
        _show_loading(user)   # "typing" dots while the request goes round IoTtalk
    except Exception as e:
        log.debug(f'Loading animation failed: {e}')

def expire_pending():
    now = time.monotonic()
    with pending_lock:
        expired = [req for req, p in pending.items() if now - p['time'] > config.METER_TIMEOUT]
        expired = [pending.pop(req) for req in expired]
    for p in expired:
        log.error(f'No answer from DormMeter for {p["type"]} {p["room"]}. Is SA_meter running, '
                  'and are both IoTtalk joins (Msg-I -> Query-O, Balance-I -> Msg-O) connected?')
        answer(p, '電表裝置暫時沒有回應，請稍後再試。')

def _expire_loop():
    while True:
        time.sleep(1)
        try:
            expire_pending()
        except Exception:
            log.exception('expire_pending failed')

# ---------- results from DormMeter through IoTtalk ----------
def is_low(msg):
    low = msg.get('low')    # set by the IoTtalk join function, when it is attached
    return bool(low) if low is not None else msg['balance'] < config.LOW_BALANCE

def handle_iottalk(msg):
    if not msg or msg.get('type') not in ('bind', 'query', 'update') or not msg.get('room'):
        log.warning(f'Ignored a Msg-O sample that is not a DormMeter result: {msg!r}')
        return
    room = msg['room']
    if msg.get('ok'):
        bot_db.record_usage(room, msg['balance'])
    if msg['type'] == 'update':
        if msg.get('ok'):
            check_low_balance(room, msg)
        else:
            log.error(f'Scheduled update for {room} failed: {msg.get("error")}')
        return

    with pending_lock:
        p = pending.pop(msg.get('req'), None)
    if p is None:
        log.warning(f'Answer for {room} arrived after the timeout (req {msg.get("req")}); dropped')
        return
    if not msg.get('ok'):
        action = '綁定' if p['type'] == 'bind' else '查詢'
        answer(p, f'{action}失敗：{msg.get("error", "未知錯誤")}')
        return
    if p['type'] == 'bind':
        old_room = bot_db.get_room(p['user'])
        bot_db.upsert_user(p['user'], room)
        if old_room and old_room != room and not bot_db.users_in_room(old_room):
            send_to_meter({'type': 'unbind', 'room': old_room})
        text = f'綁定成功！\n房號：{room}\n目前餘額：{msg["balance"]:g} 元'
    else:
        text = f'房號：{room}\n儲值餘額：{msg["balance"]:g} 元\n查詢時間：{msg.get("time", "")}'
    if is_low(msg):
        text += '\n⚠️ 餘額偏低，記得儲值！'
    answer(p, text)

def check_low_balance(room, msg):
    low, alerted = is_low(msg), bot_db.get_alerted(room)
    if low and not alerted:
        for user in bot_db.users_in_room(room):
            push(user, f'⚠️ {room} 電費餘額只剩 {msg["balance"]:g} 元，記得儲值！')
        bot_db.set_alerted(room, True)
    elif not low and alerted:
        bot_db.set_alerted(room, False)     # recharged: warn again next time it drops

# ---------- charts ----------
chart_lock = threading.Lock()   # pyplot is not thread-safe

def make_chart(room, records):
    now = time.time()
    for old in glob.glob(os.path.join(config.CHART_DIR, f'usage_{room}_*.png')):
        if now - os.path.getmtime(old) > CHART_KEEP_SECONDS:
            os.remove(old)
    name = f'usage_{room}_{uuid.uuid4().hex[:12]}.png'   # unguessable: the tunnel URL is public
    with chart_lock:
        chart_generator.generate_chart(records, os.path.join(config.CHART_DIR, name))
    return name

def chart_messages(room, header=''):
    """Summary text + 24 h chart for a room, or None when there are no records yet."""
    records = bot_db.get_records(room, 24)
    if not records:
        return None
    used = sum(max(0.0, a[1] - b[1]) for a, b in zip(records, records[1:]))
    text = f'{header}{room} 目前餘額：{records[-1][1]:g} 元\n過去 24 小時用掉約 {used:.1f} 元'
    base = tunnel.public_url()
    if not base:
        log.error('No public URL for chart images: run "python -m bot.tunnel" or set PUBLIC_URL in .env')
        return [TextMessage(text=text)]
    url = f'{base}/charts/{make_chart(room, records)}'
    return [TextMessage(text=text), ImageMessage(originalContentUrl=url, previewImageUrl=url)]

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
        send_to_meter({'type': 'unbind', 'room': room})   # nobody left: DormMeter forgets the phone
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
    return 'DormLineBot is running.'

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

@app.route('/charts/<path:filename>')
def charts(filename):
    return send_from_directory(config.CHART_DIR, filename)

def run():
    threading.Thread(target=_expire_loop, daemon=True).start()
    hour, minute = map(int, config.DAILY_REPORT_TIME.split(':'))
    scheduler = BackgroundScheduler(timezone='Asia/Taipei')
    scheduler.add_job(daily_report, 'cron', hour=hour, minute=minute)
    scheduler.start()
    url = tunnel.public_url()
    print(f'LINE webhook URL: {url}/callback' if url else
          f'No public URL for port {config.BOT_PORT} yet: run "python -m bot.tunnel" in another terminal.')
    app.run('127.0.0.1', port=config.BOT_PORT, threaded=True, use_reloader=False)
