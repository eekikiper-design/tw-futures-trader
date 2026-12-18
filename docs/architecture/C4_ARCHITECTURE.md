# C4 架構圖索引

> 使用 `c4-architecture` skill；Mermaid C4 語法。  
> 現況與目標分開，避免把尚未實作的 DataHub/FeatureStore 畫成已完成。
>
> **本目錄是現況架構的唯一入口**。頂層的 [../ARCHITECTURE.md](../ARCHITECTURE.md) 已封存（個股期貨引擎，2026-11-29 停用）。
> 三份總覽分工（各司其職，互補不重複）：
> - [PROJECT_MAP.md](PROJECT_MAP.md) — 端到端分層（L0-L7）
> - [FUNCTIONAL_ARCHITECTURE.md](FUNCTIONAL_ARCHITECTURE.md) — 功能責任＋三層（L1 交易核心 / L2 AI 監管 / L3 人）
> - [CODE_MAP.md](CODE_MAP.md) — 程式碼對應＋覆蓋度＋精簡方案

| 文件 | 內容 | 對象 |
|---|---|---|
| [c4-context.md](c4-context.md) | Level 1：系統情境、外部系統 | 所有人 |
| [c4-containers.md](c4-containers.md) | Level 2：目前 containers | 開發/架構 |
| [c4-dynamic-backtest.md](c4-dynamic-backtest.md) | 回測動態流程 | 開發 |
| [c4-dynamic-live.md](c4-dynamic-live.md) | paper/live 動態流程 | 開發/維運 |
| [c4-target-containers.md](c4-target-containers.md) | 目標架構（規劃中） | 架構 |
| [FUNCTIONAL_ARCHITECTURE.md](FUNCTIONAL_ARCHITECTURE.md) | 功能架構：三層責任（L1 自動化 / L2 AI 監管 / L3 人）、端到端交易流程、交易週期狀態機 | 所有人 |
| [CODE_MAP.md](CODE_MAP.md) | 程式碼對應（功能→檔案:行號→覆蓋度）、雙管線現況、精簡方案（10 域→5 域） | 開發/架構 |
| [VERIFICATION.md](VERIFICATION.md) | 遷移包 ↔ 功能架構逐項檢核（差異清單、決策清單） | 所有人 |

**2026-12-18 現況補記**：價差看板只呈現行情參考與獨立的 PAPER 狀態；[精確合約 PAPER 訊號](SPREAD_CONTRACT_POLICY_2026-12-18.md)不使用 TWN 替代 MTWN。[六合約採集](READONLY_CAPTURE_V1.md)僅有合成資料的離線原型，不是新常駐服務。成對 LIVE、重啟對帳與受管部署仍是[待驗收項](../plan/SPREAD_LIVE_READINESS_2026-12-18.md)，不畫為已運行容器。

## 現況 vs 目標

- **現況**：`BacktestEngine` / `LiveEngine` 已共用 `ExecutionKernel`；策略指標已部分移到 FeatureStore；dashboard 已改讀 `SnapshotRepository`；`LiveEngine` 仍直接組 status。
- **現況（2026-12-17 價差監控三層脫鉤）**：`monitor_spread.py` 已抽出「看盤／策略／交易」三層，永豐／凱基 二選一收斂到兩個 factory：
  - 看盤：`monitor/quote_source.py` 的 `make_quote_source("shioaji"|"kgi")` → `QuoteSource`（`ShioajiMdcQuoteSource` 已實作）。
  - 策略：`monitor/signal.py` 的 `compute_spread()`＋`decide_signal()`（純函數，與券商無關）。
  - 交易：`broker/factory.py` 的 `make_broker(name="shioaji"|"kgi")` → `Broker`（`ShioajiBroker`/`PaperBroker` 已實作；`KgiBroker` 待接）。
  - config：`config/config.yaml` 新增 `broker: shioaji`（未來 `quote_source:` 欄位）。
- **目標**：MarketDataHub → FeatureStore → MarketView → ExecutionKernel → MonitorSnapshot → Dashboard。

## 維護規則

1. 新增 container 時同步更新 `c4-containers.md`。
2. 目標架構變更時更新 `c4-target-containers.md`，並標記「已實作/規劃中」。
3. Mermaid 圖以 `docs/architecture/` 為準；不要在 README 複製一份。
