# FeatureStore / MarketView（Phase 1）

> 日期：2026-11-13 ｜ 狀態：ATR + Bollinger + Prior-day VA + Weekly VP + Opening Range + RSI/KD/MACD + FeatureFreshness

## 目的

把特徵計算從 strategy 內移出，讓：

- 多策略共用同一份 ATR/RSI/VP
- 特徵可被 quality / dashboard 觀察
- 策略只讀 `MarketView`，不直接碰 feed/DB/UI
- 後續多時間框架、tick/order flow 可以逐步加 provider

## 介面

```python
class FeatureProvider(Protocol):
    name: str
    def update(self, bar: Bar) -> None: ...
    def get(self, symbol: str) -> Any: ...
    def reset(self) -> None: ...

class FeatureStore:
    def add(provider)
    def update_bar(bar)
    def get(name, symbol)
    def reset()

class MarketView:
    def feature(name, symbol)
    def atr(symbol)
```

## 第一版範圍

| 項目 | 狀態 |
|---|---|
| `ATRProvider` | ✅ |
| `BollingerProvider` | ✅ |
| `PriorDayVAProvider` | ✅ |
| `WeeklyVPProvider` | ✅ |
| `OpeningRangeProvider` | ✅ |
| `RSIProvider` | ✅（`rsi_kd_macd`） |
| `KDProvider` | ✅（`rsi_kd_macd`） |
| `MACDProvider` | ✅（`rsi_kd_macd`） |
| `FeatureStore` | ✅ |
| `MarketView` | ✅ |
| BacktestEngine 整合 | ✅ |
| LiveEngine 整合 | ✅ |
| `ma_cross` 改用 shared ATR | ✅（internal ATR 保留 fallback） |
| `mean_reversion` 改用 shared ATR + Bollinger | ✅（internal 保留 fallback） |
| `market_profile_80` 改用 shared prior-day VA | ✅（internal 保留 fallback） |
| `pbd_inspired` 改用 shared weekly VP | ✅（internal 保留 fallback） |
| `opening_range_breakout` 改用 shared OR | ✅（internal 保留 fallback） |
| `range_reversal` 改用 shared OR | ✅（internal 保留 fallback） |
| FeatureFreshness | ✅ `status.json` + dashboard |
| 其他策略 | ⏳ 尚未遷移 |
| 其他特徵（RSI/VP/VWAP/regime） | ⏳ 尚未實作 |
| Feature freshness / dashboard | ✅ |

## 設計重點

1. **Strategy 宣告需求**：`MACrossStrategy.feature_config()` 回傳 `{"atr": {"period": 14}}`；engine 依此建 store。
2. **不破壞舊行為**：`ma_cross` 仍保留 internal ATR；有 view 時優先使用 shared ATR，沒有 view 時 fallback。
3. **Engine 注入**：`BacktestEngine` / `LiveEngine` 在 `__init__` 建 store 並 `strategy.set_view(MarketView(store))`。
4. **更新順序**：engine 在呼叫 `strategy.on_bar` 前先 `features.update_bar(bar)`，確保 view 與 internal 同步。
5. **StopOverlay 透明代理**：`set_view` / `feature_config` 會 delegate 到 base strategy。

## 驗證

- `FeatureStore` / `ATRProvider` / `MarketView` 單元測試
- `ma_cross` 有/無 view 的訊號與 stop/tp 完全一致
- 2330-only 5 分 K 回測：-18.3%、136 筆，與遷移前一致
- 全測試：115 passed

## FeatureFreshness

`FeatureStore` 現在會記錄每個 provider / symbol：

- `last_bar_ts` / `last_update`
- `updates`
- `ready`（特徵是否已暖機完成）
- `error`（單一 provider 失敗不拖垮其他 provider）

狀態：

| 狀態 | 意義 |
|---|---|
| `missing` | 從未更新 |
| `warming_up` | 已更新但值尚未 ready |
| `ok` | ready 且新鮮 |
| `stale` | 超過 `feature_stale_sec` / `feature_stale_bars` |
| `error` | provider 更新失敗 |

整合：
- `LiveEngine` 在每根 bar 更新 features，並在 `status.json` 寫入 `features`
- `critical`（stale/error）時**只阻擋新進場**，仍允許策略 exit 與停損/停利
- dashboard 狀態列顯示「特徵」狀態與 per-symbol 細節

## 下一步

1. 把 PBD detector 內的方框 VP 抽成 utility（暫不進 FeatureStore）。
2. 若 RSI/KD/MACD baseline 要繼續，先加 trend/time filter 並做 IS/OOS。
2. 把 `mean_reversion` 的 Bollinger 以外的指標逐步遷移。
3. 把 `MarketView` 變成策略唯一的資料入口。
