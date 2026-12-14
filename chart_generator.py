import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from datetime import datetime
import os
import matplotlib

# 設定 matplotlib 的後端為 'Agg' (Anti-Grain Geometry)
# 因為我們是在沒有螢幕(GUI)的背景環境下產生圖片，使用 Agg 可以避免跳出視窗的錯誤
matplotlib.use('Agg')

def generate_chart(records, filename="usage_chart.png"):
    """
    接收資料庫撈出來的電費紀錄，並使用 matplotlib 畫出折線圖，最後存成圖片檔。
    
    參數:
        records: 一個包含多個 Tuple 的 List，格式為 [(時間字串, 餘額), ...]
                 例如: [('2023-10-01 12:00:00', 1200.5), ('2023-10-01 13:00:00', 1195.0)]
        filename (str): 輸出的圖片檔案路徑，預設會存入 static/charts/ 資料夾
        
    回傳:
        str: 儲存成功的檔案路徑，若沒有紀錄可畫則回傳 None
    """
    # 如果傳進來的紀錄是空的，就不做任何事
    if not records:
        return None
        
    # 準備用來存放 X 軸 (時間) 與 Y 軸 (餘額) 的空陣列
    times = []
    balances = []
    
    # 將資料庫撈出來的每一筆紀錄解析並分裝
    for row in records:
        # row[0] 是時間字串 (例如 '2023-10-01 12:00:00')
        t_str = row[0]
        try:
            # 嘗試將字串轉換成 Python 的 datetime 時間物件
            t = datetime.strptime(t_str, '%Y-%m-%d %H:%M:%S')
        except ValueError:
            # 如果資料庫的時間字串帶有微秒 (例如 '2023-10-01 12:00:00.12345')
            # 這裡做一個容錯處理，把小數點後面的微秒切掉再轉換
            t = datetime.strptime(t_str.split('.')[0], '%Y-%m-%d %H:%M:%S')
            
        times.append(t)
        # row[1] 是餘額，轉換成浮點數放入 Y 軸陣列
        balances.append(float(row[1]))
        
    # 設定圖表的長寬尺寸 (10英吋 x 6英吋)
    plt.figure(figsize=(10, 6))
    
    # 畫出折線圖
    # marker='o' 讓資料點顯示為圓圈，linestyle='-' 代表實線，color='b' 為藍色
    plt.plot(times, balances, marker='o', linestyle='-', color='b', linewidth=2)
    
    # 設定圖表標題與 X, Y 軸標籤
    plt.title("Dormitory Balance (Last 24 Hours)")
    plt.xlabel("Time")
    plt.ylabel("Balance (NTD)")
    
    # 加上網格線，alpha=0.7 讓網格線稍微透明，避免太刺眼
    plt.grid(True, linestyle='--', alpha=0.7)
    
    # 設定 X 軸的時間格式
    ax = plt.gca()
    # 讓 X 軸只顯示「小時:分鐘」 (例如 14:30)
    ax.xaxis.set_major_formatter(mdates.DateFormatter('%H:%M'))
    # 自動旋轉 X 軸的時間標籤，避免擠在一起重疊
    plt.gcf().autofmt_xdate()
    
    # 確保用來存放圖片的資料夾存在，如果不存在就自動建立
    os.makedirs(os.path.dirname(filename), exist_ok=True)
    
    # 自動調整排版，讓圖表不會被裁切到
    plt.tight_layout()
    
    # 將圖表存成圖片檔
    plt.savefig(filename)
    
    # 關閉圖表釋放記憶體，這是背景執行很重要的一步
    plt.close()
    
    return filename
