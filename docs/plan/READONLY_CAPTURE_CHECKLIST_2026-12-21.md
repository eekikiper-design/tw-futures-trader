# 唯讀短窗採集｜執行清單與核准記錄

> 建立：2026-12-21。狀態：**已核准、清單定稿；真實採集尚未接線（adapter 前置未完成）。**
> 對應：`docs/architecture/READONLY_CAPTURE_V1.md`、`docs/plan/SPREAD_LIVE_READINESS_2026-12-18.md`。

## 0. 核准記錄

| 項目 | 內容 |
|---|---|
| 核准人 | 使用者 |
| 核准內容 | **唯讀行情短窗採集**（非交易、非常駐服務、不試單） |
| 範圍 | TXF／TWN／MTWN 六個精確合約的委託簿多檔深度 |
| 核准日 | 2026-12-21 |
| 解除條件 | 完成前置＋短窗驗收通過後，才可延長或進入下一階段 |

## 1. 目的

產出「同步多檔委託簿深度」原始歸檔，供後續三商品多檔**回放**驗證：整組成交率、滑價、名目偏差、未配對曝險、退出失敗，以及 7／10 日分流 A/B。

## 2. 前置條件（未完成前**不啟動**真實採集）

1. **Shioaji TXF adapter**：真實 API key／secret、`simtrade=False`、正確序列化 bid-ask callback、確認 naive datetime 時區假設。
2. **MDC TWN／MTWN adapter**：直接讀 raw `Depth.Date`／`Depth.Time`，**不能用**現有 `PyMdcQuote` wrapper（它掉時間欄位、只暴露部分檔位）。
3. **時間與契約官方核對**：MDC 整數時間格式與時區、Shioaji 時區、兩市場到期日／最後交易日／交易時段。
4. **MDC 連線獨立性**：不搶占現行連線、能獨立停止與清理（先前 `close` 曾卡住）。
5. **bounded run 入口**：登入、訂閱、observation cadence、斷線偵測、乾淨關閉。
6. **輸出目錄**：受監控、不覆寫、容量／輪替。

## 3. 訂閱清單（六個精確合約）

| feed | root | 交易所 | 近月 | 次月 |
|---|---|---|---|---|
| `shioaji` | TXF | TAIFEX | 1 | 1 |
| `spf_mdc` | TWN | SMX | 1 | 1 |
| `spf_mdc` | MTWN | SMX | 1 | 1 |

- 合約由 adapter 正規化 vendor 商品卡為 `{root, code, exchange, month, expiry}`，**不自行推測到期日**。
- 只挑尚未到期的前兩個標準月；週契約、跨月價差、連續月排除。

## 4. 時間範圍（短窗）

- 短窗：**10–15 分鐘**（先驗證「能採、能停、能追蹤時間、不干擾」）。
- 窗口選在交易時段（日盤 08:45–13:45 或夜盤 15:00–05:00），以有流動性為佳。

## 5. 執行方式（唯讀）

- 只訂閱行情、不下單、不登入現行服務、不改排程／狀態。
- 輸出目錄獨立、不覆寫既有檔案。
- 每筆 quote 記錄：`recv_ts`（接收）、`source_ts`＋`source_time_raw`（來源）、`levels`（多檔）、feed 狀態。

## 6. 停止條件

| 條件 | 動作 |
|---|---|
| 時間到 | 乾淨關閉（`close`） |
| 斷線 | 記錄後停止；不自動重連（除非重連已驗證安全） |
| 發現干擾現行連線 | **立即停止** |
| MDC `close` 卡住 | 記錄、不強殺，事後報告 |

## 7. 產出

| 檔案 | 內容 |
|---|---|
| Raw archive | `tw_futures_readonly_raw/v1`（append-only JSONL） |
| Projection | `tw_futures_readonly_projection/v1`（每 observation 一 frame） |
| 輸出路徑 | 受控目錄（建議 `data/sgx/capture/` 或 `.tmp/capture/`，不覆寫現行 `spread_signal.json` 等） |

## 8. 驗收標準

1. 六個合約都有 quote；`recv_ts` 與 `source_ts` 分開；多檔完整；斷線可追。
2. 乾淨關閉：無殘留程序、無卡死。
3. **不影響現行監控**：`spread_signal.json` 心跳正常、MDC 現行連線未中斷。
4. archive 通過 `validate`；`project` 產生合法投影。

## 9. 執行順序

1. ✅ 驗收離線歸檔與投影（已完成：413 passed、4 skipped）。
2. 準備六份訂閱清單＋來源時間核對＋採集速率／掉包檢查。
3. MDC 獨立性確認（不搶占、能獨立停）。
4. **短窗唯讀採集**（本清單授權的操作）。
5. `validate`＋`project`＋驗收。

## 10. 明確不做

- 不下單、不試單、不常駐、不改現行服務／排程。
- 不拿接收時間冒充交易所時間。
- 不把 `last_known_quote`／無 `source_ts` 的 quote 塞進回放深度。
- 不把 TWN 標成 MTWN、不把 MTWN 接到 Shioaji／SorAPI。

## 11. 回放（採集後，另行核准）

三商品多檔 replay adapter 尚待新增；舊 `replay_spread_liquidity.py` 的 `decode_frame` **不是**相容入口，不能直接餵新投影。回放政策（價格新鮮度、兩腿同步、口數、寬度）用 `source_ts` 判定，另需提供 FX、配對基準、共同交易日曆。

## 12. 與即時監控的並行（2026-12-21 實測）

- **兩條 MDC 連線可並行**：背景開第二條 MDC 連線（同 `config.json`、同帳號）＋訂閱 TWN.2612，連續 90 秒，監控 `quote.json` 維持 age 0.4–0.6s（零中斷）。
- **不需獨立 MDC 帳號**；Shioaji 兩 session 也並行正常（早先採集 1041 筆 TXF 時監控未受影響）。
- 早先監控掉線（yfinance 回退）較可能是試跑程序的 kill／`close()` 卡住，非帳號互踢。
- **保留提醒**：正式上線前做「跨日夜盤」的並行驗證；`mdck.close()` 會卡住，已加逾時守衛（`_close_mdc_guarded`，5 秒超時放棄）。
