#!/bin/bash
# Keep both DAs running in the tmux session "dormbot" (windows: meter, bot).
#   ./deploy.sh start | stop | restart | status
# A DA that exits is started again after 5 seconds. Logs: data/logs/*.log
S=dormbot
cd "$(dirname "$0")" || exit 1

running() { pgrep -f "DAI.py SA_$1\$" >/dev/null; }
up() { tmux has-session -t "=$S" 2>/dev/null; }

start() {
    if up; then echo "tmux session $S 已經在跑了（要重開請用 restart）"; return 1; fi
    if running meter || running linebot; then
        echo '有 DA 在別的終端機執行中，請先停掉，否則同一個裝置會註冊兩次：'; pgrep -af 'DAI.py SA_(meter|linebot)'; return 1
    fi
    tmux new-session -d -s "$S" -n meter "$PWD/deploy.sh _keep meter"
    tmux new-window -d -t "=$S:" -n bot "$PWD/deploy.sh _keep bot"
    echo "已啟動。看畫面：tmux attach -t $S（離開按 Ctrl+b 再按 d，不要按 Ctrl+C）"
}

# Ends the processes without deregistering, so IoTtalk keeps the devices bound in the project.
stop() { up && tmux kill-session -t "=$S" && echo '已停止'; }

status() {
    up && echo "tmux session $S：執行中" || echo "tmux session $S：沒有執行"
    running meter && echo 'DormMeter：執行中' || echo 'DormMeter：沒有執行'
    running linebot && echo 'DormLineBot：執行中' || echo 'DormLineBot：沒有執行'
    echo "最後一筆餘額：$(./venv/bin/python -c "import sqlite3; print(sqlite3.connect('file:data/bot.db?mode=ro', uri=True).execute('select max(timestamp) from usage_records').fetchone()[0])")（正常時每 15 分鐘一筆；停住代表 IoTtalk 專案裡的裝置要重新綁定）"
    for n in meter bot; do echo "--- $n 最後幾行"; tail -n 5 "data/logs/$n.log" 2>/dev/null; done
}

case $1 in
    start|stop|status) "$1" ;;
    restart) stop; sleep 2; start ;;
    _keep)      # runs inside tmux
        mkdir -p data/logs
        export PYTHONUNBUFFERED=1 PYTHONIOENCODING=utf-8
        while true; do
            "./run_$2.sh" 2>&1 | tee -a "data/logs/$2.log"
            echo "[$(date '+%F %T')] $2 結束了，5 秒後重新啟動" | tee -a "data/logs/$2.log"
            sleep 5
        done ;;
    *) echo "用法：$0 start | stop | restart | status"; exit 1 ;;
esac
