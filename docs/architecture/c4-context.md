# C4 Context — tw-futures-trader

> 範圍：目前系統（單機 Python）。外部系統以 Shioaji / TAIFEX / Telegram / 本機瀏覽器表示。

```mermaid
C4Context
  title 系統情境圖 - tw-futures-trader

  Person(trader, "個人交易者", "研究、回測、模擬/實盤、監控")
  System(tw, "tw-futures-trader", "Python 單機交易系統：資料、策略、風控、交易、監控")

  System_Ext(shioaji, "永豐 Shioaji API", "行情、帳務、委託")
  System_Ext(taifex, "TAIFEX", "台灣期貨交易所")
  System_Ext(telegram, "Telegram Bot API", "交易/錯誤通知")
  System_Ext(browser, "本機瀏覽器", "唯讀 dashboard")
  System_Ext(fs, "本機檔案系統", "CSV、SQLite、log、status.json")

  Rel(trader, tw, "執行 CLI / 查看面板")
  Rel(trader, browser, "開啟")
  Rel(browser, tw, "讀取 /api", "HTTP 127.0.0.1")
  Rel(tw, shioaji, "登入、行情、下單", "HTTPS / WebSocket")
  Rel(shioaji, taifex, "轉送行情與委託")
  Rel(tw, telegram, "發送通知", "HTTPS")
  Rel(tw, fs, "讀寫資料與狀態")

  UpdateLayoutConfig($c4ShapeInRow="3", $c4BoundaryInRow="1")
```

## 說明

- 系統**不直接連 TAIFEX**；行情與委託都經 Shioaji。
- Dashboard 只綁 `127.0.0.1`，沒有外部登入。
- 所有資料與狀態都在本機；沒有雲端服務依賴（Telegram 通知除外）。
- 實盤帳務/下單需要期貨戶與 API 權限；目前研究階段以行情資料為主。
