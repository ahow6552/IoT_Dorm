# DormBot：宿舍電費 LINE Bot（不經過 IoTtalk 的版本）

在 LINE 上綁定宿舍房號後，可以查詢電費餘額、看 24 小時的餘額折線圖。餘額偏低時 bot 會主動通知，每天晚上也會推播日報。需求和爬蟲沿用 [NYCU_TN_DORM](https://github.com/HongKai90/NYCU_TN_DORM)。

這是 `standalone` 分支：功能和 `main` 分支的 IoTtalk 版相同，但 LINE bot 和電表讀取合併成一個程式，彼此直接呼叫，不需要任何 IoTtalk 設定。

```
LINE 使用者
   │ 綁定 / 查詢 / 圖表 / 解除綁定
   ▼
LINE 平台 ──webhook──▶ ngrok ──▶ app.py（port 5002）
                                  ├─ bot/    指令、回覆與推播、圖表、日報、低餘額通知
                                  └─ meter/  記住房號的電話、讀取餘額、每 15 分鐘更新
                                                │
                                                ▼
                                         學校宿舍電費系統
```

## 和 IoTtalk 版（main 分支）的差別

| | IoTtalk 版 | 這個版本 |
|---|---|---|
| 程式 | 兩個 DA：DormMeter、DormLineBot | 一個程式：`app.py` |
| bot 和電表之間 | `Msg-I → Query-O`、`Balance-I → Msg-O` 經過 IoTtalk | 同一個程式內直接呼叫 |
| 事前設定 | IoTtalk device model、專案、兩條 Join | 不用 |
| IoTtalk 清晨重啟 | 專案綁定會消失，要重新選裝置 | 不受影響 |
| 低餘額門檻 | join function 或 `.env` 的 `LOW_BALANCE` | `.env` 的 `LOW_BALANCE` |
| 資料庫 | `data/meter.db`、`data/bot.db` | 相同格式，可以直接沿用 |

這個版本拿掉的檔案：`DAI.py`、`DAN.py`、`csmapi.py`、`SA_meter.py`、`SA_linebot.py`、`run_meter.sh`、`run_bot.sh`、`common/protocol.py`、`common/iottalk_join_function.py`，以及已經沒用到的 `bot/chart_generator.py`（套件少了 `paho-mqtt` 和 `matplotlib`）。

## 快速開始

需要：Linux、Python 3.10 以上、tmux、ngrok（已用 `ngrok config add-authtoken` 登入）。

1. **安裝**
   ```bash
   ./deploy.sh setup
   ```
   會建立 `venv/`、安裝套件、從 `.env.example` 產生 `.env`，並跑一次離線測試。

2. **建立 LINE channel**，把金鑰填進 `.env`
   1. 在 [LINE Developers](https://developers.line.biz/) 建立 Messaging API channel。
   2. Basic settings 的 **Channel secret** 填到 `LINE_CHANNEL_SECRET`。
   3. Messaging API 的 **Channel access token** 填到 `LINE_CHANNEL_ACCESS_TOKEN`。
   4. 在 LINE Official Account Manager 關閉「自動回應訊息」。

3. **啟動**
   ```bash
   ./deploy.sh start
   ```
   bot 會在 tmux 背景執行，關掉終端機或 VSCode 也會繼續跑。ngrok 的處理方式：
   - 機器上還沒有 ngrok：在同一個 tmux session 裡開一個。
   - 已經有 ngrok 在跑：在它上面多開一條 tunnel，不影響其他 tunnel。

4. **設定 webhook**
   ```bash
   ./deploy.sh webhook
   ```
   把 LINE 的 webhook 設成目前的 ngrok 網址，並請 LINE 送一次測試呼叫。看到 `✅ 成功` 就完成了。

5. **在 LINE 加 bot 好友**，傳 `綁定 D203 0912345678`（換成自己的房號和電話）。

## 日常操作

| 指令 | 做什麼 |
|---|---|
| `./deploy.sh start` | 背景啟動；當掉會在 5 秒後自動重啟 |
| `./deploy.sh stop` | 停止 |
| `./deploy.sh restart` | 重新啟動（改了程式或 `.env` 之後用） |
| `./deploy.sh status` | 有沒有在跑、各房間最新餘額、webhook 對不對、最後幾行 log |
| `./deploy.sh logs` | 即時看 log（Ctrl+C 只會停止觀看，bot 不受影響） |
| `./deploy.sh webhook` | ngrok 網址換了之後，重新設定 LINE webhook |
| `./deploy.sh test` | 離線測試 |
| `tmux attach -t dormbot-standalone` | 直接看執行畫面（離開按 Ctrl+b 再按 d，不要按 Ctrl+C） |

- **server 重開機後**：執行一次 `./deploy.sh start`。
- **ngrok 重開後網址會換**（免費版）：執行 `./deploy.sh webhook`。
- **log**：存在 `data/logs/bot.log`。
- **和 IoTtalk 版切換**：兩個版本用同一個 port 和同一個 LINE channel，同時只能跑一個，要先 `stop` 一個再 `start` 另一個。另一個版本還在跑時，`start` 會告訴你是哪個資料夾的程式佔用了 port。

## LINE 指令

| 指令 | 說明 |
|---|---|
| `綁定 <房號> <電話>` | 先實際向學校系統查一次，查得到才綁定，例如 `綁定 D203 0912345678` |
| `查詢` | 目前儲值餘額 |
| `圖表` | 過去 24 小時的餘額折線圖與用電量 |
| `解除綁定` | 刪除自己的綁定；房間沒有其他人綁定時，也會刪掉該房的電話 |

自動推播：
- **低餘額通知**：餘額低於 `LOW_BALANCE` 時，通知同房間所有綁定的人。每次跌破只通知一次，儲值後重新計算。
- **日報**：每天 `DAILY_REPORT_TIME`（預設 20:00）推播餘額和圖表。
- **推播則數**：LINE 每月的免費推播則數有限。查詢結果會盡量用回覆送出，回覆不計入則數。

圖表直接畫在 Flex Message 裡，不是圖片訊息。圖片訊息要由每個人的 LINE 自己來抓 PNG，Windows 版 LINE 曾經顯示成空白圖。圖上淺色的線段代表那段時間沒有資料。

## 設定（`.env`）

| 名稱 | 預設 | 說明 |
|---|---|---|
| `LINE_CHANNEL_SECRET` | （必填） | LINE channel secret |
| `LINE_CHANNEL_ACCESS_TOKEN` | （必填） | LINE channel access token |
| `BOT_PORT` | `5002` | bot 在本機聽的 port |
| `PUBLIC_URL` | 空白 | 對外網址；空白時自動從本機 ngrok 讀取 |
| `METER_DB` / `BOT_DB` | `data/meter.db` / `data/bot.db` | 資料庫位置；相對路徑以專案資料夾為準 |
| `LOW_BALANCE` | `100` | 低餘額門檻（元） |
| `METER_POLL_MINUTES` | `15` | 多久自動更新一次餘額 |
| `DAILY_REPORT_TIME` | `20:00` | 每日報表時間（台灣時間） |

改完 `.env` 要執行 `./deploy.sh restart`。

## 資料與隱私

- `data/meter.db`：房號 ↔ 電話。電話只用來向學校系統查詢，只有查詢成功才會存下來。
- `data/bot.db`：LINE 使用者 ↔ 房號、用電紀錄、通知狀態。
- `data/` 和 `.env` 都不進 git。這個版本不使用 IoTtalk，資料只存在這台機器、學校系統和 LINE 三處。

## 測試

```bash
./deploy.sh test
```

離線模擬整條流程，爬蟲和 LINE API 都用假的，不會連網。共 36 項檢查，涵蓋：
- 綁定、查詢、解除綁定
- 低餘額通知、圖表、日報
- 學校系統連不上、讀取時當掉
- 回覆逾時改用推播

## 專案架構

```
DormBot/
├── app.py                 程式進入點：啟動 LINE webhook、電表讀取和排程
├── deploy.sh              安裝 / 啟動 / 停止 / 狀態 / log / webhook / 測試
├── bot/                   LINE 端
│   ├── linebot_app.py     webhook、指令、回覆與推播、低餘額通知、日報
│   ├── bot_db.py          SQLite：使用者 ↔ 房號、用電紀錄、通知狀態
│   ├── flex_chart.py      用 Flex Message 畫餘額折線圖
│   ├── tunnel.py          找到或加開轉到 BOT_PORT 的 ngrok tunnel
│   └── admin.py           deploy.sh 用的檢查：最新餘額、webhook 設定與測試
├── meter/                 電表端
│   ├── service.py         房號 ↔ 電話、一次一筆的讀取佇列、定時更新
│   └── checkDorm.py       學校宿舍電費系統爬蟲（沿用 NYCU_TN_DORM）
├── common/config.py       讀取 .env 的設定
├── tests/test_flow.py     離線整體測試
├── requirements.txt
├── .env.example           設定範本（./deploy.sh setup 會複製成 .env）
└── data/                  執行時產生：資料庫、logs/（不進 git）
```

流程：
1. LINE 的訊息進到 `bot/linebot_app.py`。
2. 綁定和查詢交給 `meter/service.py` 的佇列，webhook 馬上回應 LINE，不用等學校系統。
3. 讀取在背景執行緒一筆一筆進行，學校伺服器同時只會收到一個請求。
4. 讀到結果後回呼 bot，由 bot 回覆或推播。

## 常見問題

**`start` 說 port 被佔用**：畫面會列出佔用的程式和它所在的資料夾。如果是 IoTtalk 版，到那個資料夾執行 `./deploy.sh stop`；不然就在 `.env` 改 `BOT_PORT`。

**LINE 傳訊息沒有反應**：執行 `./deploy.sh status`。
- webhook 那行是 ❌：執行 `./deploy.sh webhook`。
- 顯示 Use webhook 沒有打開：到 LINE Developers 後台打開。
- bot 沒有執行：執行 `./deploy.sh start`。

**圖表或 status 說「已經很久沒有新資料」**：用 `./deploy.sh logs` 找 `Query for ... failed`。
- `Max retries` 或 `timed out`：學校電費系統連不上，可能是系統維護，或這台機器不在可以連到它的網路。
- `Cannot find input`：房號或電話已經查不到，請重新綁定。
