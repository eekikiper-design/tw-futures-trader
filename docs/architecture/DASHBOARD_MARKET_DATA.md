# 8791 看板行情資料

- 原本的 `http.server` 繼續服務 `reports`。`publish_dashboard_history.py --watch` 獨立讀 `data/sgx/spread_monitor.csv`，只發布允許的行情及價差欄位，不複製訊號、倉位、心跳或交易明細。Windows 同時只允許一個發布器。
- 有新紀錄時約 5 秒內發布；網頁每 15 秒重抓。完整快照涵蓋近 14 日監控資料，刷新或恢復連線可回補；展示時每個五分鐘區間取最後一組可用監控樣本，不補前值、不把紙上訊號當行情。
- 舊段用既有本機 K 線；監控段是台指買賣中價及 MDC 富台報價的取樣。兩腿原始報價時間不在歷史 CSV，畫面時間是監控樣本時間，不是交易所時間。估算及非 MDC 樣本不進主圖。狀態列的 Paper 資訊是獨立來源，不用來填歷史。
- 缺口按台北時間及共同監控時段判定，含週五夜盤的週六凌晨；交易日曆以本機資料為準，未涵蓋的未來日期暫按平日估計。主圖用線顯示已有的五分鐘樣本，缺口清單保留在行情 JSON，不放在主畫面。到期日或特別時段仍需對照交易所公告。
- `backfill_dashboard_trades.py` 從公開交易所原檔重建已核對的 12/17 17:49、17:50 成交價，列於獨立表格。不能用這些成交價重建原來的中價、即時訊號或持倉。

## 重啟、重建與驗證

- Windows 一鍵啟動已包含發布器；已有監控及 8791 程序運行時，只須從專案根啟動 `.venv\Scripts\python.exe scripts\publish_dashboard_history.py --watch`，不要重跑全套啟動程序。
- HTML 模板有修改時執行 `.venv\Scripts\python.exe scripts\chart_live.py` 重建，再刷新原網址。此步驟沿用原圖表產生器的本機 K 線與歷史匯率資料依賴；歷史發布器本身不連網抓取或登入券商。
- 用 `node tests/dashboard_live_smoke.cjs` 驗證現有 HTTP 服務、主圖資料、補查表、斷線與恢復。用 `python -m pytest tests/test_dashboard_history.py tests/test_backfill_dashboard_trades.py` 測試資料層。
