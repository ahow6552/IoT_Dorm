import re
import requests
from bs4 import BeautifulSoup

# 學校宿舍電費查詢系統的網址
BASE = "http://140.113.243.122/"

# 模擬瀏覽器的 User-Agent，避免被伺服器阻擋
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
      "AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/146.0.0.0 Safari/537.36 Edg/146.0.0.0")

def extract_input_value(soup: BeautifulSoup, name: str) -> str:
    """
    透過 BeautifulSoup 尋找特定名稱 (name) 的 input 標籤，
    並取得該標籤的 value 屬性 (也就是欄位裡面的值)。
    主要用來抓取網頁回傳的姓名、餘額、查詢時間等資訊。
    """
    el = soup.find("input", attrs={"name": name})
    if not el:
        # 有些情況網頁結構改變會找不到欄位，此時拋出錯誤提示
        raise RuntimeError(f"Cannot find input: {name}")
    return (el.get("value") or "").strip()

def query_dorm(room_no: str, phone: str) -> dict:
    """
    核心爬蟲函式：模擬使用者在網頁上輸入房號與電話，並按下查詢按鈕。
    
    參數:
        room_no (str): 房間號碼，例如 "D203"
        phone (str): 綁定的電話號碼
        
    回傳:
        dict: 包含查詢結果的字典。
              成功時格式為 {"success": True, "student": 姓名, "balance": 餘額, "query_time": 查詢時間}
              失敗時格式為 {"success": False, "error": 錯誤訊息}
    """
    # 使用 Session 保持連線狀態
    s = requests.Session()
    # 設定請求標頭，偽裝成一般瀏覽器行為
    s.headers.update({
        "User-Agent": UA,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8",
        "Accept-Language": "zh-TW,zh;q=0.9,en;q=0.8,en-US;q=0.6",
    })

    # 準備 POST 請求要送出的表單資料 (Payload)
    data = {
        "__EVENTTARGET": "",
        "__EVENTARGUMENT": "",
        
        # 這些對應到網頁原始碼中 input 欄位的 name 屬性
        "ctl00$Content$BootstrapFormLayout1$edRoomNo": room_no,  # 房號輸入框
        "ctl00$Content$BootstrapFormLayout1$edPhone": phone,     # 電話輸入框
        "ctl00$Content$BootstrapFormLayout1$btnQuery": "查詢",   # 查詢按鈕的值
    }

    try:
        # 送出 POST 請求到查詢系統
        r2 = s.post(
            BASE,
            data=data,
            headers={
                "Origin": "http://140.113.243.122",
                "Referer": "http://140.113.243.122/",
                "Content-Type": "application/x-www-form-urlencoded",
            },
            timeout=15 # 設定超時時間，避免伺服器無回應卡住
        )
        r2.raise_for_status() # 若 HTTP 狀態碼不是 200 系列，會拋出例外

        # 將回傳的 HTML 丟給 BeautifulSoup 解析
        soup = BeautifulSoup(r2.text, "lxml")

        # 從解析後的 HTML 樹狀結構中，擷取我們需要的欄位值
        student = extract_input_value(soup, "ctl00$Content$BootstrapFormLayout1$edStudent")
        balance = extract_input_value(soup, "ctl00$Content$BootstrapFormLayout1$edBalance")
        query_time = extract_input_value(soup, "ctl00$Content$BootstrapFormLayout1$edQueryTime")

        # 回傳成功的結果
        return {
            "success": True,
            "student": student,
            "balance": balance,
            "query_time": query_time
        }
    except Exception as e:
        # 若發生任何錯誤 (連線失敗、找不到欄位等)，捕捉例外並回傳失敗結果
        return {
            "success": False,
            "error": str(e)
        }

# 這段程式碼只在直接執行 checkDorm.py 時會執行，方便進行單獨測試
if __name__ == "__main__":
    result = query_dorm("A123", "0987654321")
    if result["success"]:
        print("姓名:", result["student"])
        print("儲值餘額:", result["balance"])
        print("查詢時間:", result["query_time"])
    else:
        print("查詢失敗:", result["error"])