# 2026-12-30 即時看板 txf_vs_twn_live.html 資訊中斷 事件紀錄

## 概述

今日（12/30）即時看板 `http://127.0.0.1:8791/sgx/txf_vs_twn_live.html` 出現多次「資訊中斷／線停在過去／Z 劇烈下跌」的現象。經逐項排查，共有 5 個獨立根因，均已修正並 commit。本文件彙整原因與修正，供日後覆盤。

## 現象與根因（逐項）

### 1. 5 分線停在昨天（12/29 23:55）

- **現象**：看板 5 分線（c1/c2/c3 曲線）末筆停在 12/29 23:55，不到今天。
- **根因**：`chart_live.py` 的 5 分線原本讀「每日批次抓的 1 分 K」（`data/sgx/twn/twn_1min.csv` 末筆 12/29 23:59、`data/intraday/TXF_1min.csv` 末筆 12/30 05:00），inner join 後停在 12/29 23:55。這兩個 CSV 由 `fetch_minute_1k.py` 每天 07:30「補昨天」產生，**本來就非即時**，與換月無關。
- **修正**：`load_5min()` 改讀監控每分鐘寫的 `data/sgx/spread_monitor.csv`（即時，與監控同源）。線畫到現在，且 spread/z 與監控完全一致。**commit `1906893`**。

### 2. Z-score / 價差線「劇烈下跌」（假象）

- **現象**：圖表 Z 從 +1.9 一路摔到 −0.4（負值），像劇烈下跌。
- **根因**：圖表 Z 用「滾動 W10 std=0.0067」，監控平倉判準用「進場錨定 std=0.00365」——兩把尺。spread 真實收斂 0.6% ÷ 0.0067 ≈ Z 跌約 2 格，是基準差異造成的視覺暴跌，非數據錯誤。
- **修正**：有持倉時，圖表 Z 改用 `position.json` 的 `entry.baseline`（與監控一致）。**commit `5fcf735`**（同時把 `chart_live.py` 加入 keep-alive 每輪重畫）。

### 3. 下午 13:50 後 monitor 崩潰（換月 bug）

- **現象**：下午起 signal 的 `z=None`、`exec=blocked`，看板即時資訊中斷。
- **根因**：PAPER 持倉 entry 指 `TWN.2612`（12/30 13:50 到期），到期後 `evaluate()` 找不到契約 → `b=None` → 讀 `b.month` 拋 `AttributeError` 崩潰。換月未處理＋程式碼無防護。
- **修正**：entry 契約到期自動轉 active 近月（TWN.2701）＋把 `c=...b.month` 移到 None 檢查之後。**commit `73722c6`**。

### 4. Shioaji 報價半死（~24h 週期）

- **現象**：TXF 報價流停滯（`txf_mid=None`），訂閱仍在但資料不進來。
- **根因**：Shioaji 報價走 Solace 推送（bcsolace01），推送會話約 24h 壽命，時間到進入「訂閱還在但資料不進來」的半死狀態（log 一直刷 Subscription Already Exists）。
- **修正**：TXF 報價連續停滯 >300 秒 → `_relogin()` 整會話重登＋清訂閱/書本＋重訂。**commit `6f8fc02`**（12/29）。備案為「每日開盤前固定重登」，暫不啟用。

### 5. 報價 27 分鐘中斷（monitor_spread 程序死亡）

- **現象**：15:41 後 signal/spread_monitor 停止更新 27 分鐘。
- **根因**：修換月 bug 後重啟 monitor 的 job 卡逾時，`job_kill` 連帶帶走剛啟動的 monitor_spread（操作失誤，非程式 bug）。
- **修正**：重啟 monitor（`run_monitor_autostart.cmd`），報價恢復。

## 附帶修復

### 6. run_monitor_autostart.cmd 行結束符 LF→CRLF

- **根因**：先前用 edit 加 chart_live 段落時把 `.cmd` 寫成 LF-only，cmd.exe 無法解析（內容被逐 token 當命令執行），導致 keep-alive 重啟失敗。
- **修正**：轉回 CRLF。**教訓**：編輯 `.cmd/.bat` 檔後務必確認 CRLF。

### 7. 出場門檻 2.0 → 2.5

- **原因**：本次為歷史極端（Z 連續 5-6 天 >2、峰值 4.8，歷史最長僅 3 天），使用者決定提前鎖利。
- **修正**：`live_hedge_auto_exit.py` 的 `EXIT_Z` 2.0→2.5。**commit `f4daf83`**。

## 結論與教訓

1. 看板「即時資訊」有兩個來源：狀態列（JS 輪詢 spread_signal.json，即時）與 5 分線（原本讀每日批次 CSV，非即時）——來源不一致是「線停在昨天」的根因，已統一為即時源 spread_monitor.csv。
2. Z 有多把尺（滾動 W10 vs 進場錨定），圖表與監控必須用同一把，否則產生誤讀。
3. 換月是常態事件，持倉契約到期必須自動轉近月＋None 防護，否則 evaluate 崩潰。
4. Shioaji 推送會話 ~24h 半死是已知週期，靠「停滯 5 分自癒」接住；若要零空窗，備案是開盤前固定重登。
5. 編輯 .cmd/.bat 檔案務必保持 CRLF（edit 工具預設 LF，需手動轉）。

## 相關 commit

- `1906893` fix(chart): 5分線改讀 spread_monitor.csv（即時，與監控同源）
- `5fcf735` fix(chart): 圖表 Z 改進場錨定 baseline＋keep-alive 每輪重畫
- `73722c6` fix(eval): 持倉換月防崩潰（entry 到期轉 active 近月）
- `f4daf83` chore(hedge): 自動出場 Z 門檻 2.0→2.5
- `6f8fc02` fix(monitor): Shioaji TXF 報價停滯 >5 分自動重登自癒（12/29）
