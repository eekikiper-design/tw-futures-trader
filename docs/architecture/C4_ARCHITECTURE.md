# C4 架構圖索引

> 使用 `c4-architecture` skill；Mermaid C4 語法。  
> 現況與目標分開，避免把尚未實作的 DataHub/FeatureStore 畫成已完成。

| 文件 | 內容 | 對象 |
|---|---|---|
| [c4-context.md](c4-context.md) | Level 1：系統情境、外部系統 | 所有人 |
| [c4-containers.md](c4-containers.md) | Level 2：目前 containers | 開發/架構 |
| [c4-dynamic-backtest.md](c4-dynamic-backtest.md) | 回測動態流程 | 開發 |
| [c4-dynamic-live.md](c4-dynamic-live.md) | paper/live 動態流程 | 開發/維運 |
| [c4-target-containers.md](c4-target-containers.md) | 目標架構（規劃中） | 架構 |

## 現況 vs 目標

- **現況**：`BacktestEngine` / `LiveEngine` 已共用 `ExecutionKernel` 的 entry/close 核心；策略指標已部分移到 FeatureStore；dashboard 仍直接查 SQLite；`LiveEngine` 仍直接組 status。
- **目標**：MarketDataHub → FeatureStore → MarketView → ExecutionKernel → MonitorSnapshot → Dashboard。

## 維護規則

1. 新增 container 時同步更新 `c4-containers.md`。
2. 目標架構變更時更新 `c4-target-containers.md`，並標記「已實作/規劃中」。
3. Mermaid 圖以 `docs/architecture/` 為準；不要在 README 複製一份。
