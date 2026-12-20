#!/bin/bash
# DormBot（不經過 IoTtalk 的版本）：安裝、啟動、檢查都用這個腳本。
#   ./deploy.sh setup      第一次：建 venv、裝套件、產生 .env、跑離線測試
#   ./deploy.sh start      在背景執行（tmux session dormbot-standalone）；stop / restart
#   ./deploy.sh status     有沒有在跑、各房間最新餘額、LINE webhook 檢查、最後幾行 log
#   ./deploy.sh logs       即時看 log（Ctrl+C 只會停止觀看）
#   ./deploy.sh webhook    把 LINE 的 webhook 設成目前的 ngrok 網址並測試
#   ./deploy.sh test       離線測試
S=dormbot-standalone
cd "$(dirname "$0")" || exit 1
PY="$PWD/venv/bin/python"
LOG=data/logs/bot.log

need_setup() {
    [ -x "$PY" ] || { echo '還沒安裝：請先執行 ./deploy.sh setup'; exit 1; }
    [ -f .env ] || { echo '沒有 .env：請先執行 ./deploy.sh setup'; exit 1; }
    eval "$("$PY" -c 'from common import config as c
print(f"PORT={c.BOT_PORT}; PUBLIC_URL={c.PUBLIC_URL or str()}; HAS_KEYS={int(bool(c.LINE_CHANNEL_SECRET and c.LINE_CHANNEL_ACCESS_TOKEN))}")')"
    [ "$HAS_KEYS" = 1 ] || { echo '.env 裡的 LINE_CHANNEL_SECRET / LINE_CHANNEL_ACCESS_TOKEN 還沒填'; exit 1; }
}
up() { tmux has-session -t "=$S" 2>/dev/null; }
running() { pgrep -f "^$PY app.py" >/dev/null; }
port_busy() { (exec 3<>"/dev/tcp/127.0.0.1/$PORT") 2>/dev/null; }
ngrok_agent() { curl -s --max-time 2 http://127.0.0.1:4040/api/tunnels >/dev/null; }

setup() {
    command -v tmux >/dev/null || echo '⚠️ 沒有 tmux：請先安裝（例如 sudo apt install tmux），start 需要它'
    if [ ! -x "$PY" ]; then echo '建立 venv…'; python3 -m venv venv || exit 1; fi
    echo '安裝套件…'; "$PY" -m pip install -q --disable-pip-version-check -r requirements.txt || exit 1
    if [ ! -f .env ]; then cp .env.example .env; echo '已建立 .env'; fi
    echo '離線測試…'; "$PY" tests/test_flow.py 2>/dev/null | tail -n 1
    if ! grep -qE '^LINE_CHANNEL_ACCESS_TOKEN=.+' .env; then
        echo '下一步：在 .env 填入 LINE_CHANNEL_SECRET 和 LINE_CHANNEL_ACCESS_TOKEN，再執行 ./deploy.sh start'
    else
        echo '下一步：./deploy.sh start'
    fi
}

start() {
    need_setup
    command -v tmux >/dev/null || { echo '沒有 tmux：請先安裝'; exit 1; }
    if up; then echo "已經在跑了（tmux session $S）；要重開請用 ./deploy.sh restart"; return 1; fi
    if port_busy; then
        echo "port $PORT 已經被別的程式佔用，DormBot 無法啟動："
        for pid in $(pgrep -f 'DAI.py SA_|venv/bin/python app.py'); do
            echo "  $(readlink "/proc/$pid/cwd")：$(tr '\0' ' ' < "/proc/$pid/cmdline")"
        done
        echo '如果是 IoTtalk 版的 DormBot，請先到那個資料夾執行 ./deploy.sh stop；或在 .env 改 BOT_PORT。'
        return 1
    fi
    mkdir -p data/logs
    tmux new-session -d -s "$S" -n bot "$PWD/deploy.sh _keep"
    if [ -z "$PUBLIC_URL" ] && ! ngrok_agent; then
        if command -v ngrok >/dev/null; then
            tmux new-window -d -t "=$S:" -n ngrok "ngrok http $PORT"
            for _ in $(seq 10); do sleep 1; ngrok_agent && break; done
        else
            echo '⚠️ 找不到 ngrok：LINE 連不到這台機器。請安裝 ngrok，或在 .env 設定 PUBLIC_URL'
        fi
    fi
    [ -z "$PUBLIC_URL" ] && ngrok_agent && "$PY" -m bot.tunnel >/dev/null
    for _ in $(seq 15); do sleep 1; curl -s -o /dev/null "http://127.0.0.1:$PORT/" && break; done
    if curl -s -o /dev/null "http://127.0.0.1:$PORT/"; then echo "已啟動（tmux session $S）"; else
        echo "bot 沒有起來，最後幾行 log："; tail -n 15 "$LOG"; return 1; fi
    "$PY" -m bot.admin webhook
    echo "看畫面：tmux attach -t $S（離開按 Ctrl+b 再按 d）；或 ./deploy.sh logs"
}

stop() {
    if up; then tmux kill-session -t "=$S" && echo '已停止'; else echo '本來就沒有在跑'; fi
}

status() {
    need_setup
    if up && running; then echo "DormBot：執行中（tmux session $S）"
    elif up; then echo "DormBot：tmux 在，但程式正在重啟（看 ./deploy.sh logs）"
    else echo 'DormBot：沒有執行（./deploy.sh start）'; fi
    "$PY" -m bot.admin status
    echo '--- 最後幾行 log'; tail -n 5 "$LOG" 2>/dev/null
}

case $1 in
    setup|start|stop|status) "$1" ;;
    restart) stop; sleep 2; start ;;
    logs) touch "$LOG" 2>/dev/null; tail -n 30 -f "$LOG" ;;
    webhook) need_setup; "$PY" -m bot.admin set-webhook ;;
    test) need_setup; "$PY" tests/test_flow.py ;;
    _keep)      # runs inside tmux: start again 5 seconds after any exit
        export PYTHONUNBUFFERED=1 PYTHONIOENCODING=utf-8
        while true; do
            "$PY" app.py 2>&1 | tee -a "$LOG"
            echo "[$(date '+%F %T')] DormBot 結束了，5 秒後重新啟動" | tee -a "$LOG"
            sleep 5
        done ;;
    *) sed -n '2,9p' "$0" | sed 's/^# \{0,1\}//'; exit 1 ;;
esac
