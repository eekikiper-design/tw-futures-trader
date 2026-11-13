# ExecutionKernel

> 日期：2026-11-13 ｜ 版本：0.23.0

## 目的

把 backtest / live 重複的 entry/close 邏輯抽成共用核心，避免兩邊行為漂移。

## 範圍

Kernel 只負責：

```text
signal(buy/sell) → risk.screen_entry → broker.place_market_order
                 → stop/tp → journal/notify

position → close order → TradeRecord → journal/notify
```

Kernel **不負責**：

- 價格來源（backtest `bar.open` / live `_ref_price`）
- exit 訊號的 cooldown（live wrapper）
- tick 停損/停利
- quality / feature gate
- status 寫入（由 callback 注入）

## 介面

```python
kernel.execute_signal(
    signal, spec, ts,
    price=...,
    position=...,
    equity=...,
    margin_used=...,
    reference_price=...,
    in_roll_window=...,
    notify=...,
)

kernel.close_position(
    spec, pos, ref_price, ts, reason, notify=...
)
```

Callbacks：

- `on_error(message)`：backtest 不傳（例外往上拋）；live 傳 `_record_error`
- `on_event(message)`：live 傳 `_write_status`
- `on_close_error(symbol)`：live 設定 10 秒 cooldown
- `notifier`：live 傳 Notifier；backtest 不傳

## 重構結果

| 項目 | 之前 | 之後 |
|---|---|---|
| entry order/risk/stop | backtest/live 各一份 | Kernel |
| close/trade record | backtest/live 各一份 | Kernel |
| 價格來源 | 各引擎 | 各引擎 |
| live cooldown | live | live wrapper |
| 錯誤處理 | 各引擎 | callback |
| status/notify | 各引擎 | callback/notifier |

## 驗證

- 115 項測試通過
- 2330-only 5 分 K ma_cross 回測：-18.30%、136 筆、勝率 27.21%，與重構前完全一致
- live 測試（進場、shutdown 平倉、status、quality critical exit）全部通過

## 還沒做

- 把 tick exit levels / session flatten 也納入 kernel
- 把 rollover 邏輯納入 kernel
- 把 backtest/live 的 price provider 抽象成 interface
- 用 kernel 執行 paper/live 的真實模擬單測試（目前是 integration tests）
