# FeatureStore / MarketView（Phase 1）

> 日期：2026-11-13 ｜ 狀態：第一版（ATR + Bollinger）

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
| `FeatureStore` | ✅ |
| `MarketView` | ✅ |
| BacktestEngine 整合 | ✅ |
| LiveEngine 整合 | ✅ |
| `ma_cross` 改用 shared ATR | ✅（internal ATR 保留 fallback） |
| `mean_reversion` 改用 shared ATR + Bollinger | ✅（internal 保留 fallback） |
| 其他策略 | ⏳ 尚未遷移 |
| 其他特徵（RSI/VP/VWAP/regime） | ⏳ 尚未實作 |
| Feature freshness / dashboard | ⏳ 下一步 |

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
- 全測試：97 passed

## 下一步

1. 把 `pbd` 的 Volume Profile、`mp80` 的 prior VA 遷移到 FeatureStore。
2. 加 `FeatureFreshness`：每個 feature 的 last_update / stale。
3. Dashboard 顯示 feature 狀態。
4. 才把 `MarketView` 變成策略唯一的資料入口。
