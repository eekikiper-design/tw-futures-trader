# OrderBook / AccountSnapshot

> 日期：2026-11-13 ｜ 版本：0.26.0

## 1. OrderBook

新增 `models.OrderBook` / `PriceLevel`：

```python
OrderBook(
    symbol="2330",
    ts=...,
    bids=(PriceLevel(100.0, 10), ...),
    asks=(PriceLevel(100.5, 11), ...),
)
```

提供：

- `best_bid` / `best_ask`
- `spread` / `mid`
- `bid_depth` / `ask_depth`
- `imbalance`
- `as_dict()`

### ShioajiSession

`_handle_bidask()` 現在：

- 解析 BidAskFOPv1 的 5 檔 `bid_price/bid_volume/ask_price/ask_volume`
- 依價格排序（買高→低、賣低→高）
- 存成 `OrderBook`
- 同步更新 `Tick` 的最佳買賣價/量
- 保留 `_quotes` 第一檔相容層

`session.book_for(symbol)` 可取得最新 book。

### ShioajiBroker

下單前優先使用：

- 5 秒內的 `book.best_ask` / `book.best_bid`
- 沒有 book 或過期才 fallback `snapshots()`

這減少了「每筆下單都打 snapshot」的頻率，並保留 depth/spread 進 log。

## 2. AccountSnapshot

`models.AccountSnapshot` 擴充：

```python
AccountSnapshot(
    ts=...,
    equity=...,
    realized_pnl=...,
    unrealized_pnl=...,
    margin_used=...,
    positions=[...],
    available_margin=...,
    initial_margin=...,
    maintenance_margin=...,
    margin_call=...,
    risk_indicator=...,
    source="shioaji" | "local_fallback",
    stale=False,
)
```

`ShioajiBroker.account_snapshot()`：

- 5 秒 TTL，避免打爆帳務 API
- `api.margin(account=futopt_account)` 取 equity / available / initial / maintenance / margin_call / risk_indicator
- positions 用本地 `_positions`（由 sync_positions / fills 維護）
- 失敗時 fallback 本地 equity + `source=local_fallback` / `stale=True`
- `equity` 改讀 snapshot，降低重複查詢

## 3. Status / Dashboard

`status.json` 新增：

```json
{
  "account": {
    "equity": 1000000,
    "available_margin": 800000,
    "initial_margin": 200000,
    "maintenance_margin": 160000,
    "margin_call": 0,
    "risk_indicator": 250,
    "source": "shioaji",
    "stale": false
  },
  "order_health": {
    "state": "Healthy",
    "report_subscribed": true
  }
}
```

Dashboard 顯示：

- 可用保證金
- 風險指標
- 帳務來源（shioaji / local_fallback）
- 委託回報 health（Healthy / polling）

## 4. 驗證

- `test_bidask_stores_full_depth`：5 檔、best、spread、depth
- `test_account_snapshot_maps_margin_fields`：margin 欄位映射、source=shioaji
- `test_account_snapshot_falls_back_when_margin_fails`：fallback/stale
- 全測試 **124 passed**

## 5. 尚未做

- OrderBook 尚未進 ExecutionKernel 的 liquidity/slippage guard
- AccountSnapshot 尚未週期性 `list_positions` 對帳
- `margin_call` / `risk_indicator` 尚未觸發 halt
- BidAsk depth 尚未做 dashboard 深度圖
- 尚未用真實模擬行情驗證 5 檔 callback
