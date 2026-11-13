# Shioaji 資料盤點 × 資料流架構

> 日期：2026-11-13 ｜ 版本：0.26.0
> 對象：永豐 Shioaji Python SDK 1.7.x（本專案 pin `>=1.7.10,<2`）
> 注意：本文以 **Python 物件欄位** 為主；HTTP/SSE 的欄位名不同（例如 Python `snap.ts`、HTTP `datetime`），不可混用。

## 1. 結論

Shioaji 能取得的資料遠多於目前專案使用量。目前專案只用了：

- 契約：`code / contract_size / multiplier / tick / delivery_month / last_trading_date / target_code`
- 行情：FOP Tick 的 `code/datetime/close/volume`、BidAsk 第一檔、Snapshot 的 `close/buy_price/sell_price`
- 歷史：KBar 的 `Open/High/Low/Close/Volume`
- 帳務：`margin.equity`、`list_positions` 的 code/qty/direction/price
- 委託：`status.status / deals / deal_quantity / order.id`

**沒有用到但很有價值的資料**：

1. BidAsk 2–5 檔與深度（slippage / 流動性）
2. Tick 的 `total_volume`、`underlying_price`、買賣方總量（order flow / basis）
3. Snapshot 的 open/high/low/volume/change/limit 狀態（開盤/漲跌停/量比）
4. Margin 的 initial/maintenance/risk_indicator/available_margin（風控）
5. Position detail / settlements / trading limits（對帳）
6. Order event 的 event_id / op_code / seqno / timestamps（audit / latency / dedup）
7. Historical ticks / daily quotes / scanners（研究與 universe）
8. Contract 的 tick_value / limit_up/down / dynamic_banding / spec_kind（風控與換月）

## 2. 資料流總圖

```mermaid
flowchart LR
  C[Contracts] --> CS[ContractSpec]
  K[Historical KBars] --> F[ShioajiDataFeed]
  T[Tick / BidAsk] --> S[ShioajiSession]
  S --> A[BarAggregator]
  A --> B[Bars]
  F --> B
  B --> FS[FeatureStore]
  B --> BT[BacktestEngine]
  B --> LE[LiveEngine]
  FS --> MV[MarketView]
  MV --> ST[Strategy]
  ST --> EK[ExecutionKernel]
  SN[Snapshots] --> EK
  M[Margin / Positions] --> R[RiskManager]
  O[Order callbacks / Trades] --> EK
  EK --> J[Journal]
  EK --> MS[MonitorSnapshot]
  J --> MS
  MS --> D[Dashboard]
```

目前缺口：

- `Tick/BidAsk` 只保留最後 tick + 第一檔，沒有 `OrderBook` / `TickEvent` 正規化。
- `OrderEvent` 只進 session deque，尚未進 journal / monitor。
- `Margin` 只取 equity，其他欄位沒有進 risk。
- `DailyBar` / `HistoricalTick` 沒有 model / feature。

## 3. 商品與契約資料（Contracts）

### 取得方式

```python
base = api.contracts.get("2330")                 # BaseContract
infos = api.contracts.futures("QFF")             # 期貨 Info
infos = api.contracts.futures_by_underlying(base)
info = api.contracts.info(base)                   # typed Info（按需載入）
```

### 可用欄位（FuturesInfo）

| 欄位 | 型別 | 意義 | 目前使用 | 建議用途 / 時機 |
|---|---|---|---|---|
| `code` | str | 商品代碼 | ✅ | 契約解析、下單 |
| `name` | str | 名稱 | ✅ log | dashboard / 報告 |
| `root` | str | 商品根代碼 | ❌ | 多契約/換月 grouping |
| `delivery_month` | str | 交割月 | ✅ | 換月 |
| `delivery_date` | date | 到期/交割日 | ❌ | 換月提醒 |
| `last_trading_date` | date | 最後交易日 | ✅ | rollover |
| `begin_date` | date | 開始交易日 | ❌ | 契約生命週期 |
| `underlying_kind` | str | S/I/E/C | ❌ | 商品分類 |
| `underlying_code` | str | 標的代碼 | ❌ | 股票期貨 basis / 對應現貨 |
| `multiplier` | float | 契約乘數 | ✅ | 損益/風控 |
| `contract_size` | float | 契約規模 | ✅ | 大小型契約選擇 |
| `size_unit` | str | 規模單位 | ❌ | 顯示/風控 |
| `quote_ccy` | str | 報價幣別 | ❌ | 多幣別（目前 TWD） |
| `tick` | float | 最小跳動 | ✅ | 價格合法化 |
| `tick_value` | float | 每跳價值 | ❌ | 以「跳」計的風險/停損 |
| `tick_basis` | str | fixed/price/premium | ❌ | 動態 tick 計算 |
| `tick_rule` | str | tick rule | ❌ | 同上 |
| `spec_kind` | str | index_fut/stock_fut/... | ❌ | 策略/風控分類 |
| `decimal_locator` | int | 價格小數位 | ❌ | 價格格式化 |
| `dynamic_banding` | bool | 動態價格穩定措施 | ❌ | 極端行情風控 |
| `flow_group` | str | 流量管制組 | ❌ | rate/flow 設計 |
| `reference` | float | 參考價 | ❌ | 漲跌停/開盤參考 |
| `limit_up` / `limit_down` | float | 第一階段漲跌停 | ❌ | 下單前價格檢查 |
| `limit_up_2/3`、`limit_down_2/3` | float | 第二/三階段 | ❌ | 動態漲跌停 |
| `update_date` | date | 資料日期 | ❌ | 契約快取新鮮度 |

**使用時機**

- 每日開盤前：重新 resolve 契約、檢查 `update_date` / `last_trading_date`。
- 下單前：用 `limit_up/down` + `dynamic_banding` 檢查價格。
- 風控：用 `tick_value` / `multiplier` 將「跳」轉成金額。
- 多契約：用 `root` / `underlying_code` 做換月與 basis。

## 4. 即時行情（Tick / BidAsk / Snapshot）

### Tick（TickFOPv1）

取得：`api.subscribe(contract, quote_type=sj.QuoteType.Tick)` + `set_on_tick_fop_v1_callback`

| 欄位 | 意義 | 目前使用 | 建議用途 / 時機 |
|---|---|---|---|
| `code` | 合約代碼 | ✅ | 對應 symbol |
| `datetime` | 台灣時間 | ✅ | bar timestamp |
| `open/high/low` | 當日 OHLC | ❌ | 即時 OHLC / 開盤區間 |
| `close` | 最新價 | ✅ | tick price |
| `volume` | 單筆量 | ✅ | bar volume |
| `total_volume` | 累計量 | ❌ | 量比/爆量/流動性 |
| `underlying_price` | 標的價格 | ❌ | 股票期貨 basis / 現貨連動 |
| `bid_side_total_vol` | 買方總量 | ❌ | 買賣壓力 |
| `ask_side_total_vol` | 賣方總量 | ❌ | 買賣壓力 |

**使用時機**

- 盤中：`total_volume` 做 volume burst / 量比；`underlying_price` 做 basis。
- 執行：`bid_side_total_vol/ask_side_total_vol` 做 imbalance，避免逆勢吃單。
- 品質：`open/high/low` 與 bar 聚合比對，偵測 tick 異常。

### BidAsk（BidAskFOPv1）

取得：`api.subscribe(..., QuoteType.BidAsk)` + `set_on_bidask_fop_v1_callback`

| 欄位 | 意義 | 目前使用 | 建議用途 / 時機 |
|---|---|---|---|
| `bid_price[0..4]` | 買 1–5 檔 | ✅ 存 OrderBook | 深度、支撐 |
| `bid_volume[0..4]` | 買量 1–5 檔 | ✅ 存 OrderBook | 深度、滑價 |
| `ask_price[0..4]` | 賣 1–5 檔 | ✅ 存 OrderBook | 深度、壓力 |
| `ask_volume[0..4]` | 賣量 1–5 檔 | ✅ 存 OrderBook | 深度、滑價 |

**使用時機**

- 下單前：spread / 深度不足 → 降口數或延後。
- 執行：估算 marketable limit 的滑價；避免在 1 檔薄量吃單。
- 風控：買賣價差過大時阻擋新進場。

> 2026-11-13 更新：`ShioajiSession` 已保存 5 檔 `OrderBook`；下單前優先用 book，5 秒過期才 fallback snapshot。深度尚未進 ExecutionKernel 的 liquidity guard。

### Snapshot

取得：`api.snapshots([contract])`

| 欄位 | 意義 | 目前使用 | 建議用途 / 時機 |
|---|---|---|---|
| `open/high/low/close` | 當日 OHLC | 只用 close | 開盤/區間/前日比較 |
| `volume` / `total_volume` | 量 | ❌ | 量比/流動性 |
| `amount` / `total_amount` | 成交金額 | ❌ | 均價/流動性 |
| `average_price` | 均價 | ❌ | VWAP 近似 |
| `change_price/rate/type` | 漲跌 | ❌ | 漲跌停/異常 |
| `yesterday_volume` | 昨日量 | ❌ | 量比 |
| `volume_ratio` | 量比 | ❌ | 爆量 |
| `buy_price/buy_volume` | 買價/量 | 只用 buy_price | 下單參考 |
| `sell_price/sell_volume` | 賣價/量 | 只用 sell_price | 下單參考 |
| `tick_type` | 內外盤 | ❌ | 成交方向 |
| `ts` | 時間 | ❌ | 快照新鮮度 |

**使用時機**

- 開盤前/開盤：`open` / `yesterday_volume` / `volume_ratio` 判斷 gap / 量能。
- 下單前：`buy_price/sell_price` + `buy_volume/sell_volume` 取代每筆重新 snapshot。
- 風控：`change_type` 為 LimitUp/LimitDown 時禁止追價。

## 5. 歷史資料

| API | 主要欄位 | 目前使用 | 建議用途 / 時機 |
|---|---|---|---|
| `api.kbars()` | `ts, Open, High, Low, Close, Volume, Amount` | OHLCV；Amount 未用 | 回測、VWAP、流動性、VP |
| `api.ticks()` | `ts, close, volume, bid/ask vectors` | ❌ | tick 回測、order flow、滑價模型 |
| `api.daily_quotes()` | date, OHLCV, amount, change | ❌ | 日線關卡、gap、prior close、多時間框架 |
| `api.snapshots()` | 見上 | 只用三欄 | 盤中快照 |
| `api.scanners()` | 排行/篩選 | ❌ | universe / 相對強弱 / 量能 |
| `api.credit_enquiry()` | 融資券 | ❌ | 股票專用；個股期貨不直接適用 |
| `api.short_stock_sources()` | 借券來源 | ❌ | 股票專用 |

**使用時機**

- 研究：historical ticks 做 microstructure；daily quotes 做日線 filter。
- 回測：KBar `Amount` 做 VWAP / 成交金額過濾。
- 盤前：daily quotes 取 previous close / daily ATR / gap。
- Universe：scanners 盤後選標的；不要盤中高頻呼叫。

## 6. 帳務與風控

### Margin

取得：`api.margin(account=api.futopt_account)`

| 欄位 | 意義 | 目前使用 | 建議用途 / 時機 |
|---|---|---|---|
| `equity` | 權益數 | ✅ AccountSnapshot | 風控 equity |
| `equity_amount` | 權益總值 | ❌ | 對帳 |
| `initial_margin` | 原始保證金 | ✅ AccountSnapshot | 開倉前檢查 |
| `maintenance_margin` | 維持保證金 | ✅ AccountSnapshot | 追繳風險 |
| `available_margin` | 可用保證金 | ✅ AccountSnapshot | 口數上限 |
| `margin_call` | 追繳金額 | ✅ AccountSnapshot | 立即 halt |
| `risk_indicator` | 風險指標 | ✅ AccountSnapshot | 風控燈號 |
| `future_open_position` | 期貨未平倉損益 | ❌ | 即時 P&L |
| `today_future_open_position` | 今日未平倉 | ❌ | 當沖/留倉 |
| `future_settle_profitloss` | 結算損益 | ❌ | 日結 |
| `order_margin_premium` | 委託保證金 | ❌ | 下單前估算 |
| `fee` / `tax` | 費用/稅 | ❌ | 成本對帳 |
| `plus_margin` / `collateral_amount` | 加收/擔保品 | ❌ | 風險 |

**使用時機**

- 開盤前：initial/maintenance/available → 今日可交易口數。
- 下單前：order_margin_premium + available_margin。
- 盤中：margin_call / risk_indicator → halt。
- 收盤：future_open_position / settle P&L / fee/tax → 日報對帳。

### Positions / Detail / Settlements / Limits

| API | 主要欄位 | 目前使用 | 建議用途 / 時機 |
|---|---|---|---|
| `api.list_positions()` | code, quantity, price, direction, pnl, id | code/qty/direction/price | 定期對帳、PnL |
| `api.list_position_detail()` | detail P&L / 成本 | ❌ | 交易歸因 |
| `api.settlements()` | 交割/結算 | ❌ | 日結對帳 |
| `api.list_profit_loss()` | 損益 | ❌ | 日報 |
| `api.trading_limits()` | 額度 | ❌ | 股票/融資；期貨保證金為主 |

**使用時機**

- 啟動 + 每 30–60 秒：`list_positions` + `margin` 對帳。
- 收盤：settlements / profit_loss → 日報。
- 每週：position_detail → 策略歸因。

## 7. 委託與成交回報

### Trade / Order

`api.place_order()` 回 `Trade`；`Trade` 是 live view（1.7.6+）。

| 欄位 | 意義 | 目前使用 | 建議用途 / 時機 |
|---|---|---|---|
| `order.id` | 委託 ID | ✅ | audit / cancel |
| `status.status` | PendingSubmit/Submitted/PartFilled/Filled/Cancelled/Failed/Rejected | ✅ | 狀態機 |
| `status.deal_quantity` | 成交量 | ✅ | fill qty（不再用 requested 猜） |
| `status.deals[]` | 成交明細 price/quantity | ✅ | 加權價 |
| `status.order_datetime` | 委託時間 | ❌ | latency |
| `status.modified_time` | 更新時間 | ❌ | audit |
| `order.seqno` / `ordno` | 序號 | ❌ | 對帳 |
| `event_id` | 回報事件 ID | ✅ callback 記錄 | dedup / sequence |
| `operation.op_code/op_msg` | 成功/失敗 | ❌ | 錯誤分類 |
| `trade_id` | deal 對應 | ✅ callback 記錄 | deal/order 關聯 |

### Order event / health

- `api.set_order_callback(cb)`：已加入 `ShioajiSession`。
- `api.subscribe_trade(account)`：已加入；失敗會 fallback polling。
- `api.update_status(account)`：已加入 `reconcile_orders()`，但尚未定期呼叫。
- `api.trade_cache_health(account)`：已加入 `order_health()`，尚未進 dashboard。

**使用時機**

- 下單後：callback 即時更新，`_wait_for` polling 只作 fallback。
- 每 30–60 秒：`reconcile_orders()` 修復漏回報。
- Dashboard：order health / last event / fill latency。
- 事故：event_id / seqno / op_code 做 audit。

## 8. 其他資料（目前未用）

| 類別 | API | 使用時機 |
|---|---|---|
| 市場訊號 | `subscribe_scanner` / 漲跌停/急拉/爆量 | 盤中 alert / regime；先做觀察，不急著交易 |
| 加值指數 | calculated index / index components | 台指期 context；個股期貨較間接 |
| Watchlist | `api.watchlist` | universe 管理；目前 config symbols 已足夠 |
| Combo | `api.contracts.combo_futures` / combo order | 價差/組合策略；目前單腿，不需要 |
| 選擇權 | options contracts / greeks? | 目前只做股票期貨，不需要 |

## 9. 對應到目前架構

| 資料 | 正規化模型 | 現在位置 | 建議位置 |
|---|---|---|---|
| Contract | `ContractSpec` | `broker/shioaji.py` | `data/contracts` + daily refresh |
| KBar | `Bar` | `data/shioaji_feed.py` | `MarketDataHub.history` |
| Tick | `Tick` | `ShioajiSession` | `MarketDataHub.stream` + `OrderBook` |
| BidAsk | 只有 first-level `_quotes` | `ShioajiSession` | `OrderBook` / `ExecutionKernel` |
| Snapshot | 無 model | `ShioajiBroker.snapshot` | `Snapshot` model + pre-trade |
| Margin | 只取 equity | `ShioajiBroker.equity` | `AccountSnapshot` + RiskManager |
| Position | `Position` | `ShioajiBroker` | `AccountSnapshot` + reconciliation |
| Order event | deque | `ShioajiSession` | `OrderEvent` model + journal/monitor |
| Daily quote | 無 | 無 | `DailyBar` + daily features |
| Historical tick | 無 | 無 | research-only |

## 10. 優先順序

P0（live 前）：

1. BidAsk 2–5 檔 → `OrderBook`，用於滑價/口數。
2. Margin 全欄位 → `AccountSnapshot`，用於 risk gate。
3. Position detail / settlements → 每日對帳。
4. Order event / health → dashboard。
5. Contract `limit_up/down` / `tick_value` → 下單前檢查。

P1（研究/paper）：

6. Snapshot open/high/low/volume/change → 開盤/量比。
7. Historical ticks → order flow / 滑價模型。
8. Daily quotes → 日線 filter / gap。
9. `kbars.Amount` → VWAP/流動性。

P2：

10. Scanners / signals / enriched index。
11. Combo / options（目前不需要）。

## 11. 一句話總結

Shioaji 的資料可以支撐「契約 → 行情 → 特徵 → 執行 → 帳務 → 監控」完整鏈；目前專案只用了其中約 20–25%。下一個最高投報率的資料不是更多策略，而是 **BidAsk 深度 + Margin/Position 對帳 + Order event/health**。
