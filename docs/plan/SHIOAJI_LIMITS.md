# Shioaji API 使用限制（官方）

> 來源：https://sinotrade.github.io/zh/tutor/limit/
> 目的：寫排程/子代理/下單程式時，避免「額度用盡」。

## 次數限制

| 類別 | 方法 | 限制 |
|---|---|---|
| 行情查詢 | `credit_enquires`、`short_stock_sources`、`snapshots`、`ticks`、`kbars` | 10 秒 50 次；盤中 `kbars`≤270、`ticks`≤10 |
| **帳務查詢** | `list_profit_loss_detail`、`account_balance`、`list_settlements`、`list_profit_loss`、`list_positions`、**`margin`** | **5 秒 25 次** |
| 委託 | `place_order`、`update_status`、`update_qty`、`update_price`、`cancel_order` | 10 秒 250 次 |
| 訂閱 | `api.subscribe()` | 200 個上限 |
| 連線 | 同一 `person_id` | 5 個連線（`login()` 即建立一個） |
| 登入 | `api.login()` | 一天 1000 次 |

## 流量限制

- 期貨 0 口（近 30 日）：**每日 500MB**。
- 期貨 1–1000 口：2GB；>1000 口：10GB。
- **流量於開盤日早上 8:00 重置**。

## 違規處置

- 流量超限 → 行情查詢回空值，其餘不受影響。
- 次數超限 → 暫停服務 1 分鐘。
- 當日連續超限 → 暫停 IP/ID 使用權。
- 暫停期間重試 `login()` 無效、可能延長暫停；需先修程式，再聯絡 Shioaji（Telegram/Discord）。

## 官方「合理使用規範」（重點）

1. 即時行情用「訂閱」（`api.subscribe()`/SSE），**勿用 `snapshots`/`ticks`/`kbars` 輪詢取代**。
2. 歷史行情盤後查、查完快取、避免重複查。
3. 委託狀態用「主動回報」（callback/SSE），**勿用 `update_status()` 輪詢**。
4. 每個程式行程維持**一個**登入連線，避免反覆 `login()`。
5. 收到錯誤先看意義（如 `api.usage()` 查流量），再決定是否重試。

## 實務守則（本專案）

- **保證金查核**：排程每 30 分 + 交易時段才查；查後 `api.logout()`（2026-12-17 已修）。
- **監控 daemon**：一個連線常駐（`monitor_spread.py --daemon`），勿重複登入。
- **下單引擎（SpreadBroker）**：登入一次、用 callback 收委託回報，勿輪詢 `update_status`。
- 若遇「額度已用盡」→ 先 `api.usage()` 看流量/連線，再修使用方式，勿重試登入。

## 歷史案例

- **2026-12-17**：保證金查核子代理每 5 分跑一次 = 一天 288 次「AI 子代理調用」，吃光 **DeepSeek（AI 模型）token 額度**（並非 Shioaji 流量）。→ 改 30 分 + 交易時段才查（AI 調用 288 → 約 10–15 次/天）+ 查後 `logout()` 後解決。

## 其他額度（非 Shioaji）

- **DeepSeek（AI 模型）額度**：每個「子代理」執行都會消耗 token。頻繁排程（如每 5 分）會快速吃光額度 → 排程頻率要克制，用「交易時段 + 較長間隔」。
- **FinMind 額度**：免費版約 600 檔/天（HTTP 402）；用於台股動能策略的股價/月營收/股利下載。
