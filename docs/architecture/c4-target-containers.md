# C4 Containers — 目標架構（規劃中）

> **重要：這是目標架構，不是目前全部已實作。** 現況請看 [c4-containers.md](c4-containers.md)。
> 目標：資料流/指標/監控/UI 解耦；策略用 declarative requirements。

```mermaid
C4Container
  title 容器圖 - tw-futures-trader（目標架構，部分尚未實作）

  Person(trader, "個人交易者", "研究/交易/監控")
  System_Ext(shioaji, "Shioaji API", "行情/委託")
  System_Ext(telegram, "Telegram", "通知")
  System_Ext(browser, "瀏覽器", "唯讀 UI")

  System_Boundary(tw, "tw-futures-trader（目標）") {
    Container(sources, "Source Adapters", "Python", "CSV / Shioaji / Replay / Synthetic")
    Container(hub, "Market Data Hub", "Python", "FeedSupervisor / TimeframeService")
    Container(features, "FeatureStore", "Python", "ATR/RSI/KD/MACD/VWAP/VP/MP/OR/regime")
    Container(quality, "QualityMonitor", "Python", "raw + feature freshness")
    Container(view, "MarketView", "Python", "依 DataRequirement 裁切唯讀視圖")
    Container(execution, "ExecutionKernel", "Python", "backtest/live 共用 entry/exit")
    Container(snapshot, "MonitorSnapshotBuilder", "Python", "固定 schema DTO")
    ContainerDb(journal, "Journal", "SQLite", "交易日誌/品質/報告")
    Container(report, "Reporting", "Python", "日報/週報")
    Container(dash, "Dashboard", "HTTP + HTML/JS", "只讀 snapshot/API")
  }

  Rel(trader, execution, "執行研究/交易")
  Rel(sources, hub, "normalize events")
  Rel(hub, features, "bars/ticks")
  Rel(hub, quality, "raw events")
  Rel(features, quality, "feature freshness")
  Rel(features, view, "read-only features")
  Rel(view, execution, "strategy context")
  Rel(execution, journal, "decisions/fills/trades")
  Rel(execution, snapshot, "trade state")
  Rel(quality, snapshot, "quality state")
  Rel(snapshot, dash, "JSON DTO")
  Rel(execution, shioaji, "行情/委託")
  Rel(execution, telegram, "通知")
  Rel(browser, dash, "HTTP")
```

## 目標容器說明

| Container | 現況 | 目標 |
|---|---|---|
| Source Adapters | 有（`data/base.py`） | registry + capability validation |
| Market Data Hub | 部分（aggregator/feeds） | 統一事件、timeframe、backfill |
| FeatureStore | 無（策略內計算） | 共用 ATR/RSI/VP/VWAP/MP |
| QualityMonitor | 有 raw stream + CSV gate | 加 feature freshness / backfill |
| MarketView | 無 | 策略只讀此介面 |
| ExecutionKernel | 無（backtest/live 各一套） | 共用 entry/exit/risk |
| MonitorSnapshotBuilder | 無（LiveEngine 直接組 status） | 固定 schema |
| Dashboard | 直接查 SQLite | 只讀 snapshot/API |

> 注意：上面的 Mermaid 是 **目標示意圖**；`dash -> journalist` 這種錯誤關係已移除，dashboard 只讀 snapshot/API，不直接寫 journal。
