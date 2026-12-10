# Shioaji 使用稽核（Usage Audit）

> 日期：2026-11-13 ｜ 專案版本：0.24.1 ｜ SDK pin：`shioaji>=1.7.10,<2`
> 2026-11-19 更新：已升級至 `shioaji==1.7.11`，全套 218 tests 通過；登入統一加上 `force_refresh=True`，避開 1.7.6+ 在 API Key 含 `signed=False` 帳戶時回 `406 Account Not Acceptable` 的問題。以下其餘內容仍為 2026-11-13 的稽核結果。
> 範圍：目前專案的 Python adapter / data feed / paper/live 路徑
> 結論先講：**paper 模式可繼續；正式 live 下單尚未 Go。**

## 1. 稽核方法與證據等級

依據：

- 本地 `shioaji` skill 的 1.7.x 功能參考（`ORDERS.md`、`STREAMING.md`、`MARKET_DATA.md`、`ACCOUNTING.md`、`PREPARE.md`、`CONTRACTS.md`、`CONCEPTS.md`）
- 官方文件 <https://sinotrade.github.io/>
- 官方 repo <https://github.com/Sinotrade/Shioaji>
- 專案程式：`src/tw_futures/broker/shioaji.py`、`src/tw_futures/data/shioaji_feed.py`、`config.py`、`engine/live.py`
- 專案測試：`tests/test_shioaji_adapter.py`（4 個 mock/轉換測試）

證據等級：

| 等級 | 意義 |
|---|---|
| L1 | 程式 + 單元/整合測試（mock） |
| L2 | 程式有實作，但只有 mock 或完全沒測 |
| L3 | 官方文件有語意，專案未實作/未驗證 |
| L4 | 需要真實模擬帳號才能確認 |

**重要限制：目前沒有任何一個測試真的登入永豐模擬環境、送出委託、收到回報。**
所以本文件不會把「程式有寫」當成「API 已驗證」。

## 2. 已使用 API 矩陣

| # | 專案呼叫 | 位置 | 專案用途 | 官方語意/注意 | 測試 | 判定 |
|---|---|---|---|---|---|---|
| 1 | `sj.Shioaji(simulation=...)` + `api.login()` | `broker/shioaji.py:88-91` | 登入 | 一個 login = 一條連線；模擬/正式在 process 啟動時決定 | mock only | L2 |
| 2 | `api.logout()` | `broker/shioaji.py:374` | 關閉 | 登出釋放連線 | 無 | L2 |
| 3 | `api.activate_ca()` | `broker/shioaji.py:98-108` | 正式環境 CA | 正式下單必要；模擬不需要；`person_id` 選填 | 無 | L3/L4 |
| 4 | `api.contracts.get()` / `.futures()` / `.futures_by_underlying()` | `broker/shioaji.py:253-281` | 契約解析 | 1.7 Contract V2；`api.contracts` 為新介面；Info 按需載入 | 只有 `_choose_front` mock | L1/L2 |
| 5 | `api.subscribe(..., QuoteType.Tick/BidAsk)` | `broker/shioaji.py:326-337` | 訂閱行情 | callback 要先註冊；訂閱是長連線；R1/R2 HTTP 需 `target_code` | 無 | L2 |
| 6 | `set_on_tick_fop_v1_callback` / `set_on_bidask_fop_v1_callback` | `broker/shioaji.py:128-129` | 期貨/選擇權 tick/bidask | FOP 專用 callback；callback 要輕量 | 無 | L2 |
| 7 | `api.unsubscribe()` | `broker/shioaji.py:362-370` | 取消訂閱 | 與 subscribe 對稱 | 無 | L2 |
| 8 | `api.snapshots([contract])` | `broker/shioaji.py:343` | 下單前取買賣價 | 一次最多 500 檔；空陣列不等於 API 失敗 | 無 | L2 |
| 9 | `api.kbars()` | `data/shioaji_feed.py:52-58` | 歷史 1 分 K | 單次 ≤30 天；`ts` 奈秒已是台灣牆鐘 | L1（timestamp/chunk） | L1 |
| 10 | `sj.FuturesOrder(...)` + `api.place_order()` | `broker/shioaji.py:486-501` | 期貨下單 | `LMT` + `IOC`；第一次 status 可能 `PendingSubmit` | `_trade_to_fill` mock | L2 |
| 11 | `api.update_status(trade=trade)` | `broker/shioaji.py:454` | 等成交 | 官方：callback/SSE 優先；`update_status` 只用於漏回報/對帳；`trade` 版不修復 order health | 無 | L2 |
| 12 | `api.cancel_order(trade)` | `broker/shioaji.py:460` | 逾時取消 | 取消後仍需確認狀態 | 無 | L2 |
| 13 | `trade.status.status` / `deals` / `deal_quantity` | `broker/shioaji.py:427-548` | 成交解析 | `PartFilled` 是中間狀態；IOC 未成交會 Cancelled，屬正常 | L1（加權價 mock） | L1/L2 |
| 14 | `api.margin(account=api.futopt_account)` | `broker/shioaji.py:400-406` | 權益 | 期貨保證金；模擬可能回預設 0 | 無 | L2 |
| 15 | `api.list_positions(account=...)` | `broker/shioaji.py:565-590` | 啟動同步部位 | 空 list 可能正常；需確認帳戶類型 | 無 | L2 |
| 16 | `api.futopt_account` | `broker/shioaji.py:396` | 期貨帳戶 | 需期貨戶；沒有就拒絕下單 | 無 | L2 |
| 17 | `api.ticks()` | 文件提到，程式未實作 | — | 歷史 tick | 無 | L3 |

## 3. 高風險發現

### H1 — 委託回報（部分處理）

現況（2026-11-13 更新）：

- 已加 `set_order_callback`、`subscribe_trade(futopt_account)`、`order_health()`、`reconcile_orders()`。
- `_wait_for()` 仍保留 0.2 秒 `update_status(trade=trade)` 作為 polling fallback。
- `reconcile_orders()` 尚未由 LiveEngine 定期呼叫。
- order health 尚未進 dashboard。

官方語意：

- `place_order()` 第一次可能是 `PendingSubmit`，不是最終確認。
- 1.7.6+ 主動回報會投影進 Trade cache，**callback 優先**；`update_status` 只用於 callback/SSE 不可用、漏回報或對帳。
- `update_status(trade=trade)` **不會**修復 order health；只有 `update_status(account)` 會做 health 對帳。

影響：

- 漏回報、sequence gap、pending report 時，程式可能等到 timeout 才取消。
- 沒有 order health 可觀測性，live 事故難診斷。

已完成：

1. `set_order_callback` 已註冊，event_id / operation / trade_id / code / price / quantity 會記錄。
2. `subscribe_trade` 已加入；失敗會 fallback polling。
3. `reconcile_orders()` 已封裝 `update_status(account)` + health。

待完成：

4. LiveEngine 定期呼叫 `reconcile_orders()`。
5. Dashboard 顯示 order health / last event。
6. smoke test 驗證 callback → status → fill 的順序。

### H2 — 部分成交（已處理，仍需 live 驗證）

現況（2026-11-13 更新）：

- `_wait_for()` 將 `PartFilled` 視為 IOC 終端狀態。
- `_trade_to_fill()` 不再用 `requested_qty` fallback；只接受 `deals` 加總或 `deal_quantity`。
- `deal_quantity == 0` 且無 deals → `OrderRejected`，不建立 Fill。
- Cancelled 但 `deal_quantity > 0` 可建立部分成交 Fill；完全沒成交則拒絕。

已完成：

1. IOC policy：成交多少算多少；剩餘自動取消。
2. 不得用 requested_qty 猜成交量。
3. 新增 3 個 mock tests（無成交量、PartFilled、order callback）。

待完成：

4. 真實 simulation 的 PartFilled smoke test。
5. 部分成交後與 `list_positions` 對帳（H3）。

### H3 — 部位/權益對帳（基本處理）

現況（2026-11-13 更新）：

- `AccountSnapshot` 已包含 equity / available / initial / maintenance / margin_call / risk_indicator。
- `LiveEngine._reconcile_account()` 每 `account_reconcile_sec` 同步 positions + order health。
- `RiskManager.check_account()` 會用 margin_call / available / stale 阻擋新進場。
- `sync_positions()` 保留同 qty 部位的停損/停利，避免對帳抹掉風控狀態。

待完成：

- 部位不一致時自動 halt + Telegram（目前 sync 以券商為準）。
- `risk_indicator` 實際門檻未驗證。

原始問題：

- `sync_positions()` 只在 LiveEngine `_prepare()` 啟動時呼叫一次。
- 進場後 `_positions` 由本地 `apply_fill` 更新，沒有定期與券商比對。
- `equity` 每次呼叫 `api.margin()`；失敗才 fallback 本地公式。
- `margin_used` 是本地公式，不是券商實際占用。

風險：

- 手動平倉、部分成交、重啟、當機後本地部位與券商不一致。
- 模擬帳務的 margin 可能為 0，fallback 會讓風控看到不同權益。
- 沒有 settlements / 實際保證金占用。

建議：

1. 定期（例如每 30–60 秒）`list_positions` + `margin` 對帳。
2. 不一致時 halt 新進場，發 Telegram，要求人工確認。
3. 區分「模擬 margin 預設 0」與「真實查詢失敗」。

### H4 — 沒有重連 / 重新訂閱機制（高）

現況：

- `ShioajiSession` 沒有斷線偵測、backoff、re-login、re-subscribe。
- `close()` 只 unsubscribe + logout。
- StreamQualityMonitor 會偵測 tick/bar stale，但只會阻擋新進場，不會恢復行情。

風險：

- 網路斷線後行情停止，策略不再更新；持倉仍在。
- 重新啟動會失去 session state，需人工處理。

建議：

1. 讀官方 reconnect/session recovery 語意後，實作 supervisor：
   - 偵測 stale tick / callback 停止
   - logout → login → 重新註冊 callback → 重新 subscribe
   - 失敗時 halt + 通知
2. 不要在 callback 內直接重連（會阻塞）。

### H5 — 正式/模擬與 CA 只有 config 檢查（高）

現況：

- `config.py` 檢查 `production` / `simulation` 不可同時 true；paper 不可 production。
- `connect()` 在 production 且沒 CA 時拒絕。
- 但沒有在登入後檢查 API 實際 `simulation` 狀態、帳戶 `signed`、CA 到期。

風險：

- 設定與實際 server mode 不一致時，可能誤送正式單。
- 帳戶未簽署/CA 過期時，production 登入成功但下單被拒。

建議：

1. 登入後 assert `api.simulation == cfg.simulation`（以 SDK 實際欄位為準）。
2. production 檢查 account `signed` + CA expiry。
3. live 啟動前的「雙人確認」或 explicit `--i-understand-live` flag。

### M1 — 契約解析與換月（中）

現況：

- `_choose_front()` 優先 code 尾碼 `R1`，否則用 `delivery_month` 排序。
- 解析後快取；沒有每日重新解析/換月。
- 依賴 `contract_size` / `multiplier` / `tick` / `last_trading_date`。

風險：

- 連續月 R1 的 `target_code` / 換月日可能變動；快取過期會下到舊契約。
- 股票期貨大小型契約可能選錯。

建議：

1. 每日開盤前重新 `resolve()`。
2. 用 Contract V2 Info 的 `last_trading_date` / `target_code` 驗證。
3. rollover 前後加 smoke test。

### M2 — 速率與延遲（中）

現況：

- 每筆下單前 `snapshots()` 一次。
- `equity` 可能每次呼叫 `margin()`。
- `_wait_for` 0.2 秒 polling。
- 官方限制：報價查詢 50/10s、帳務 25/5s、連線 5/人。

風險：

- 高頻 paper/live 可能撞報價/帳務限制。
- 在市價快速變動時，snapshot → order 的價格可能落後。

建議：

1. 用既有 tick/bidask 快取，不要每筆重新 snapshot。
2. equity/margin 加 TTL cache。
3. 以 callback 取代 polling；polling 只做 reconciliation。
4. 壓測 1 天 paper 的 API 呼叫數。

### M3 — IOC 未成交被當成錯誤（中）

現況：

- `_wait_for()` 回 `Cancelled` → `OrderRejected`。
- 官方：IOC/FOK 沒成交會立刻 Cancelled，這是正常結果，不是錯誤。

影響：

- 正常無成交會被記成 error、觸發 Telegram/錯誤計數，干擾監控。

建議：

- 區分 `no_fill` 與 `rejected/failed`；`no_fill` 只記 decision，不記 error。

### M4 — 歷史資料與 timestamp（低/已驗證）

現況：

- `date_chunks` 29 天，低於 30 天上限。
- `kbars.ts` 直接 `pd.to_datetime`，再 `tz_localize(TAIPEI)`，沒有 +8。
- 測試覆蓋 timestamp 與 chunk。

判定：**L1，低風險**。但仍然沒有用真實 `api.kbars()` 驗證欄位大小寫/空回應。

### M5 — Contract V2 相容性（中）

現況：

- 使用 1.7 的 `api.contracts`，不是舊 `api.Contracts`，方向正確。
- 但 `_choose_front` 直接讀 `contract_size` / `multiplier` / `delivery_month` 等 Info 欄位，沒有明確處理 lazy load / typed info / 更新事件。

建議：

- 用 `CONTRACT_FIELDS.md` 核對欄位。
- 加一個「契約 schema」smoke test，登入後印出 resolved contract 的關鍵欄位。

### M6 — 測試覆蓋（高）

現有 `tests/test_shioaji_adapter.py` 只有：

- `date_chunks`
- `kbars_to_frame`
- `_choose_front`
- `_trade_to_fill`

沒有：

- 真實 login
- subscribe callback
- place/cancel/update_status
- partial fill
- reconnect
- margin/list_positions
- production/CA gate

## 4. 建議的 Simulation Smoke Test（尚未執行）

前提：**只使用 simulation key / 模擬帳號；不送正式單；不把金鑰貼到對話。**

| # | 測試 | 通過標準 |
|---|---|---|
| S1 | import + version | `shioaji.__version__` 與 pin 一致 |
| S2 | simulation login | 回傳帳戶 list；有 `futopt_account` |
| S3 | contract resolve | 2330/2317 解析到預期 QFF/CDF，multiplier/tick 正確 |
| S4 | snapshots | 取得 close/bid/ask；非交易時段可接受空 |
| S5 | subscribe tick/bidask | 60 秒內收到 callback；symbol 對應正確 |
| S6 | kbars chunk | 跨 60 天查詢成功；timestamp=09:01 不偏移 |
| S7 | place 1-lot IOC | 回報 `Filled` 或正常 `Cancelled`（no-fill）；不得把 no-fill 當 exception |
| S8 | cancel pending | 掛遠價單 → cancel → 最終 `Cancelled` |
| S9 | margin/list_positions | 可讀；与本地部位比對 |
| S10 | session close | unsubscribe + logout 不拋錯 |
| S11 | restart/reconnect | 重啟後可重新 login/subscribe；部位可同步 |
| S12 | production gate | **不送單**；只檢查 simulation flag / signed / CA expiry |

## 5. Go / No-Go

| 模式 | 判定 | 理由 |
|---|---|---|
| backtest | Go | 不碰 Shioaji 下單 |
| paper（Shioaji 行情 + PaperBroker） | Conditional Go | 先过 S1–S6、S10；不涉及真實委託 |
| live（ShioajiBroker 真單） | **No-Go** | H1/H2/H3/H4/H5 未解；沒有真實模擬下單測試 |
| production | **No-Go** | 需要 CA/signed 檢查 + 正式環境唯讀 smoke |

## 6. 優先順序

P0（live 前必須）：

1. S1–S6、S10 simulation smoke
2. H2 部分成交政策 + 不得用 requested_qty 猜
3. H1 order callback / account reconciliation
4. H5 production/simulation runtime guard
5. H3 定期部位/權益對帳

P1：

6. H4 reconnect/resubscribe supervisor
7. M1 每日契約重新解析
8. M3 no-fill 與 error 分離

P2：

9. M2 rate/latency 壓測
10. M5 Contract V2 schema 驗證
11. 完整 order health dashboard

## 7. 我現在能說什麼 / 不能說什麼

可以說：

- 目前 adapter 的 paper/live 骨架方向正確。
- 契約解析、KBar timestamp、加權成交價有基本 mock 測試。
- 官方文件對 `update_status`、`PartFilled`、IOC no-fill、account health 的語意，與目前程式有明確落差。

不能說：

- 「Shioaji API 已全部熟悉」。
- 「live 下單已可用」。
- 「模擬盤已驗證」。
- 「部分成交已正確處理」。

## 8. 参考

- 官方文件：<https://sinotrade.github.io/>
- 官方 repo：<https://github.com/Sinotrade/Shioaji>
- 本地 skill：`~/.agents/skills/shioaji/references/ORDERS.md`, `STREAMING.md`, `MARKET_DATA.md`, `ACCOUNTING.md`, `PREPARE.md`, `CONTRACTS.md`, `CONCEPTS.md`
