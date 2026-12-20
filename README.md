# DormBot：經過 IoTtalk 的宿舍電費 LINE Bot

以 [NYCU_TN_DORM](../../NYCU_TN_DORM) 的宿舍電費查詢為需求，改成兩個 IoTtalk 裝置，所有指令和電費資料都經過 IoTtalk 轉送。

```
LINE 使用者
   │ 綁定 / 查詢 / 解除綁定
   ▼
DormLineBot ──Msg-I──▶ IoTtalk ──Query-O──▶ DormMeter ──爬蟲──▶ 學校電費系統
 (LineBot model)                              (DormMeter model)
   ▲                                             │  每 15 分鐘自動更新
   └───Msg-O◀── IoTtalk ◀──Balance-I─────────────┘
```

- **DormMeter**（虛擬感測器）：爬宿舍電費系統，結果送到 `Balance-I`；從 `Query-O` 接收指令。電話號碼只存在這一端的資料庫（`data/meter.db`）。
- **DormLineBot**（課程的 LineBot model）：接收 LINE webhook，把指令送到 `Msg-I`；從 `Msg-O` 收結果後回覆或推播。負責綁定資料、用電紀錄、圖表和低餘額通知（`data/bot.db`）。

## 1. IoTtalk 設定（class.iottalk.tw）

### 1-1 建立 DormMeter device model

| Device feature | 方向 | 參數 |
|---|---|---|
| `Balance-I` | IDF | 1 個，Type `string`，Min/Max 0，Unit None |
| `Query-O` | ODF | 1 個，Type `string`，Min/Max 0，Unit None |

在 [Device Feature Management](https://classgui.iottalk.tw/dfm)（class.iottalk.tw 首頁 → Platform Services）操作：

1. **建 Balance-I**：Type 選 `IDF` → DF Name 點 `add new DF` → Number of parameters 保持 1 → 參數 Type 從 `float` 改成 `string` → Save → 名稱輸入 `Balance-I`。
2. **建 Query-O**：Type 選 `ODF`，其餘同上，名稱輸入 `Query-O`。
3. **建 model**：點左上角的 `Device Feature` 切換成 `Device Model` → DM Name 點 `add new DM` → 左邊清單 Type 選 `IDF`，勾 `Balance-I` → Type 換 `ODF`，勾 `Query-O` → Save → 名稱輸入 `DormMeter`。

### 1-2 在專案中加入裝置並連線

先執行兩個 DA（見第 3 節），裝置上線後在專案頁面：

1. 加入 **DormMeter** model，選擇裝置 `DormMeter`。
2. 加入 **LineBot** model，選擇裝置 `DormLineBot`。
3. 連兩條線：
   - **Join 1**：`DormLineBot.Msg-I` → `DormMeter.Query-O`
   - **Join 2**：`DormMeter.Balance-I` → `DormLineBot.Msg-O`
4. 兩條線都**不要掛 join function**。低餘額由 bot 自己判斷（見第 4 節）；第 1 組也要求合併前拿掉，因為函式一出錯，整個 Project 的資料都會停。

兩個裝置的 device_id 依機器固定產生，重新啟動仍是同一台裝置。如果重啟後連線不見了，在專案頁面重新連上即可。

### 1-3 經過 IoTtalk 的資料格式（JSON 字串）

```text
Msg-I → Query-O
  {"type":"bind",  "req":"a1b2c3d4","room":"D203","phone":"0912345678"}   ← 只有綁定時帶電話
  {"type":"query", "req":"a1b2c3d4","room":"D203"}
  {"type":"unbind","room":"D203"}

Balance-I → Msg-O
  {"type":"query", "req":"a1b2c3d4","room":"D203","ok":true,"balance":812.5,"time":"..."}
  {"type":"update","room":"D203","ok":true,"balance":812.5,"time":"..."}    ← 每 15 分鐘
  失敗時：{"ok":false,"error":"..."}
```

課程的 IoTtalk server 和 MQTT broker 是全班共用帳密，所以 LINE user ID 和姓名不會經過 IoTtalk；電話只在綁定時經過一次。bot 用 `req` 對應回發問的使用者。

## 2. LINE 設定

1. 在 [LINE Developers](https://developers.line.biz/) **新開一個** Messaging API channel。
2. 把 Channel secret 和 Channel access token 填到 `.env` 的 `LINE_CHANNEL_SECRET`、`LINE_CHANNEL_ACCESS_TOKEN`。
3. 關閉「自動回應訊息」。
4. Webhook URL 等第 3 節開好 tunnel 後再填。

## 3. 執行

**長時間運行**（用 tmux，關掉 SSH 或 VSCode 也會繼續跑）：

```bash
cd /ahow/IoT/DormBot
./deploy.sh start         # 啟動；另有 stop / restart / status
tmux attach -t dormbot    # 看畫面：Ctrl+b n 切換視窗，Ctrl+b d 離開（不要按 Ctrl+C）
```

程式當掉會在 5 秒後自動重啟，log 在 `data/logs/`。server 重開機後要再執行一次 `./deploy.sh start`，ngrok 也要重開。IoTtalk 網頁不用開著，但專案裡的裝置和兩條 Join 要保持連上。

**課程的 IoTtalk server 會在清晨 5 點左右重啟**（12/9 和 12/17 都觀察到），重啟後專案裡的裝置綁定會消失，資料就停住。每天用 `./deploy.sh status` 看「最後一筆餘額」，停住的話到專案頁面重新選一次兩個裝置。

**手動執行**（開發時用）：

```bash
cd /ahow/IoT/DormBot
./run_meter.sh            # 終端機 1：DormMeter DA
./run_bot.sh              # 終端機 2：DormLineBot DA + webhook（port 5002）
./venv/bin/python -m bot.tunnel   # 終端機 3：在已經在跑的 ngrok 上多開一條 tunnel 到 5002，印出 webhook URL
```

把終端機 3 印出的 `https://.../callback` 貼到 LINE Developers → Messaging API → Webhook URL，打開 Use webhook，按 Verify。

`tunnel.py` 透過 ngrok 本機 API 加開 tunnel。注意：ngrok agent 重啟後這條 tunnel 會消失，要重跑 `./venv/bin/python -m bot.tunnel` 並更新 webhook URL。

圖表為什麼不用圖片訊息：圖片訊息要由每個人的 LINE 自己到我們的網址抓 PNG。Windows 版 LINE 從來沒有對 DormBot 的圖發出請求（ngrok 紀錄裡查不到），聊天室裡就是一張空白圖；同一台電腦抓舊 bot 的圖卻正常，原因還沒查到。所以 2026-12-17 起改用 Flex Message，把折線圖（格線、金額與時間刻度）直接畫在訊息裡，淺色線段代表那段時間沒有資料。原本的「開啟原圖」按鈕已拿掉，bot 也不再產生 PNG。

## 4. LINE 指令

| 指令 | 說明 |
|---|---|
| `綁定 <房號> <電話>` | 電表端會先實際查一次，成功才綁定，例如 `綁定 D203 0912345678` |
| `查詢` | 查目前儲值餘額 |
| `圖表` | 過去 24 小時的餘額折線圖與用電量 |
| `解除綁定` | 刪除綁定；該房間沒有其他人綁定時，電表端也會刪掉電話 |

自動推播：
- 餘額偏低時通知同房間所有綁定者。等級變嚴重才通知，同一個等級只通知一次，儲值後重新計算。
- 每天 `DAILY_REPORT_TIME`（預設 20:00）推播日報。
- 推播（push）有每月免費則數限制；查詢結果盡量用回覆（reply），回覆不計入則數。

### 低餘額規則（第 1 組的規則）

規則來自第 1 組的 [dormlink.py](dormlink.py)，由 [bot/power_alert.py](bot/power_alert.py) 套用到每一間房。先算出過去 7 天平均一天用多少（D），有儲值的那一段不算：

| 等級 | 條件 | 通知文字 |
|---|---|---|
| 0 | 夠用 | 不通知 |
| 1 | 剩不到 7 天份（餘額 ≤ 7 × D） | 「電費剩 135 元，最近平均一天用 20 元，大約還能用 6 天，記得加值」 |
| 2 | 剩不到一半（餘額 < 3.5 × D） | 同上，結尾是「請快加值！」 |

紀錄還不到一天、算不出 D 時，改用固定門檻：100 元以下是等級 1，低於 50 元是等級 2。`查詢` 的回覆在等級 1 以上也會附上這段文字。

### 第 1 組警報站的電費燈

`.env` 設定 `POWER_LIGHT_ROOM=房號` 後，bot 啟動時會多開一個 IoTtalk 裝置 **DormLink**。它把這一間房的餘額和平均用量送到 `PowerUse-I`，第 1 組警報站的電費燈就會照上面的等級閃或恆亮。留空就不啟動 DormLink。

- 只能選一間房：DormLink 的資料裡沒有房號。
- `dormlink.py`、`iot_device.py` 是第 1 組提供的檔案，原封不動放在根目錄；她們給新版時直接覆蓋。
- DormLink 的裝置編號存在 `data/.mac_dormlink`，不要刪；刪掉會變成新裝置，要在 GUI 重新綁定。
- DormLink 要放在第 1 組的 `Car_project`（老師要求兩組合併成一個 Project），第 1 組的對接說明和接線圖放在本機的 `connected/`（不進 git）。
## 5. 測試

```bash
./venv/bin/python tests/test_flow.py
```

離線模擬整條流程：LINE webhook → Msg-I → IoTtalk → Query-O → DormMeter → Balance-I → Msg-O → LINE。爬蟲和 LINE API 用假的，不會連網。共 43 項檢查，涵蓋綁定、查詢、低餘額通知、電費燈、圖表、日報、逾時、隱私和解除綁定。

## 檔案

```
DormBot/
├── deploy.sh                     用 tmux 長時間運行兩個 DA
├── run_meter.sh / run_bot.sh     手動啟動單一 DA
├── SA_meter.py                   DormMeter DA：Balance-I / Query-O、爬蟲工作佇列、定時更新
├── SA_linebot.py                 DormLineBot DA：Msg-I / Msg-O
├── DAI.py  DAN.py  csmapi.py     IoTtalk Dummy_Device 框架（原封不動）
├── dormlink.py  iot_device.py    第 1 組提供：DormLink 裝置與低餘額規則（原封不動）
├── meter/                        電表端
│   └── checkDorm.py              宿舍電費爬蟲（沿用 NYCU_TN_DORM）
├── bot/                          LINE Bot 端
│   ├── linebot_app.py            LINE webhook、指令、回覆/推播、圖表、日報
│   ├── bot_db.py                 SQLite：使用者 ↔ 房號、用電紀錄、通知狀態
│   ├── flex_chart.py             聊天室裡的餘額折線圖（LINE Flex Message，不用下載圖片）
│   ├── power_alert.py            低餘額規則（第 1 組的）、啟動 DormLink 送電費燈
│   ├── chart_generator.py        畫 PNG 折線圖（沿用 NYCU_TN_DORM），目前沒有用到
│   └── tunnel.py                 取得 / 加開 ngrok tunnel
├── common/                       兩端共用
│   ├── config.py                 讀取 .env 的設定
│   └── protocol.py               經過 IoTtalk 的 JSON 訊息格式
├── connected/                    和第 1 組對接的規格、接線圖、檢查筆記（只在本機，不進 git）
├── tests/test_flow.py            離線整體測試
├── data/                         執行時產生：meter.db、bot.db、charts/（不進 git）
└── .env                          密鑰與設定（不進 git，範本是 .env.example）
```
