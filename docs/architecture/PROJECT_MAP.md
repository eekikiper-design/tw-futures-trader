# 專案架構 Map（Canonical）

> 日期：2026-11-16 ｜ 版本：0.91.0
> 這是目前端到端架構的單一入口；子系統細節見各 architecture 文件。

### 2026-12-21｜採集線實測 + 常駐/watchdog 修正（以下 12-18 表保留作架構基線）

| 路徑 | 目前程式與邊界 |
|---|---|
| 唯讀採集（已接線） | `monitor/live_capture.py`（Shioaji TXF bid-ask + MDC TWN/MTWN raw depth → `CaptureSession`）＋ `scripts/capture_spread_live.py`（bounded CLI，短窗唯讀）＋ `tests/test_live_capture.py`。**實測通過**：全三檔 1763 筆（TXF 1041 + MDC 722），MDC 時鐘保持 `raw_unparsed`。見[執行清單](../plan/READONLY_CAPTURE_CHECKLIST_2026-12-21.md)。 |
| MTWN 深度發布器（解除進場 blocked） | `spf-twn/mtwn_quote.py`（keep-alive 第 5 程序）→ 寫 `data/sgx/mtwn_depth.json`，讓 `check_execution → sgx_inputs` 讀到 MTWN 深度 → `execution_check` 從 `blocked:mtwn_exchange_depth_unavailable` 變 `ready`。 |
| 回放引擎（全微型 vs 混合） | `scripts/replay_multi_leg.py`：走簿成交模型（吃多檔、VWAP/滑價），比較 18 MTWN vs 1 TWN+8 MTWN 的整組成交率。初步（60s）混合滑價較低（+2.81bp vs +8.86bp）。 |
| 採集器競態修復 | `readonly_capture.py` 的 `ArchiveWriter` 加 `threading.Lock`，修 seq 重複（Shioaji＋MDC 兩 callback 併發寫入競態）；實測 1000 併發 quote seq 連續。 |
| 監控健康 | `watchdog_spread.py`：reason ∈ {evaluation_failed, sgx_exchange_depth_unavailable, baseline_unavailable} → 告警 `evaluation_blocked:<reason>`（2026-12-24 起）；market_closed 不告警；真故障另寫 `data/sgx/health_snapshot.json`。`monitor_spread.py`：接近門檻預警（\|Z\|>1.6、debounce）＋分批平倉。 |
| 常駐 | 監控 venv 已改**獨立 Python 3.12**（不再綁 DSH runtime）；MDC 兩連線可並行（不需獨立帳號）；`mdck.close()` 加逾時守衛。`spf-twn/` 已 git-init（源碼納管、排除密鑰/DLL/runtime）。 |

### 2026-12-21 傍晚｜訊號統一 TXF×TWN + 執行腿混合

| 路徑 | 目前程式與邊界 |
|---|---|
| 訊號 Z 統一 | 看盤與執行訊號都改用 **TXF × TWN**（大型、乘數 40）：`evaluate`/`sgx_inputs`/`check_execution` 讀 `data/sgx/twn_depth.json`＋`load_baseline()`（6 年滾動 mean/std）。移除 `pair_baselines.json`（TXF×MTWN 精確配對基準）依賴；TWN 與 MTWN 同指數、價格幾乎相等（比值 1.0001、CV 0.01%），Z 同步，故不需第二條線。 |
| 執行腿（混合） | `executable.py`：1 TXF : 1 TWN + 8 MTWN（= 18 微等效）。PAPER 固定最小規模、假設保證金充足；動態保證金口數屬 LIVE 交易邏輯，與 PAPER 分開。`QTY={"TXF":1,"TWN":1,"MTWN":8}`。 |
| 深度發布（雙根） | `spf-twn/mtwn_quote.py` 改雙根：同時發布 `twn_depth.json`＋`mtwn_depth.json`（近/次月最佳 bid/ask）。 |
| 看板即時持倉 | `chart_live.py` JS 依 `spread_signal.json` 的 `position`＋`position_ts` 即時加「做空/做多」箭頭＋持倉陰影；`monitor_spread.py` 補 `position_ts` 欄位。 |
| 委託/成交持久化（B2 起） | `execution/ledger.py`（唯一真實狀態 SQLite：WAL＋`orders/fills/system_state` 三表、outbox 先落盤、`INSERT OR IGNORE` 去重、`SUM(fill_qty)` 部位重算、`open_orders` 重啟停送）＋ `execution/reconcile.py`（啟動對帳三方核對：券商查無此單→ABORT、晚到成交→RECONCILE 補寫、部位不符→HALTED、無 UNKNOWN 且部位一致→RUNNING）。**未接券商 SDK**（屬實盤驗收 C）。 |

### 2026-12-18｜現行價差管線（以下舊表保留作架構基線）

| 路徑 | 目前程式與邊界 |
|---|---|
| 看盤／展示 | `monitor_spread.py` 的 TXF × TWN 參考資料 → `publish_dashboard_history.py` → 唯讀看板；獨立於 PAPER 狀態，不重建成交或訊號。見[看板資料契約](DASHBOARD_MARKET_DATA.md)。 |
| PAPER 訊號 | TXF × **MTWN** 精確合約、多條行情閘門、逐配對基準 → `monitor/executable.py` → `monitor_spread.py`；不把 TWN 或連續月參考值代入。見[選約規則](SPREAD_CONTRACT_POLICY_2026-12-18.md)。新路徑未在原程序部署驗收。 |
| 離線採集／研究 | `monitor/readonly_capture.py` 歸檔與投影 → 待接三商品多檔回放；現有 `monitor/liquidity_replay.py` 不接受新投影冒充舊深度。見[採集契約](READONLY_CAPTURE_V1.md)。 |
| 執行／復原 | `broker/spread_broker.py`、`execution/restart.py` 有離線保護；成對 LIVE、持久化委託對帳仍未接線。見[實盤驗收計畫](../plan/SPREAD_LIVE_READINESS_2026-12-18.md)。 |

## 1. 結論

專案**有架構化**，但不是所有層都在同一張圖裡：

- 程式分層：有
- C4 context/container：有
- 資料層：有，且有多個 adapter + Data Steward
- 研究分析方法：有，但部分在 `scripts/`、部分在 `src/`
- 研究歷程/報告：有，但缺單一索引
- 顯示渲染層：有 dashboard，但偏舊的 engine/status，未整合新 research/agent/paper
- 交易執行層：有 paper/backtest；live 尚未接（期貨戶）
- 風控/營運：有 Risk Manager / Ops / Data Steward 排程

這份 `PROJECT_MAP.md` 補上端到端 Map 與層級責任。

## 2. 端到端 Map

```mermaid
flowchart TB
    H[Human / Lead] --> G[L0 Governance]
    G --> P[L6 Presentation]
    G --> R[L3 Research & Analysis]
    R --> K[L1 Knowledge]
    R --> X[L4 Risk]
    X --> E[L5 Execution]
    E --> D[L2 Data]
    D --> S[Storage]
    P --> S
    K --> P
    R --> P
    O[L7 Ops / Monitoring] --> D
    O --> E
    O --> P
```

### 分層

| 層 | 名稱 | 主要內容 | 狀態 |
|---|---|---|---|
| L0 | Governance | Lead、Research OS、決策、live 批准 | 有 |
| L1 | Knowledge | research docs、findings、knowledge graph、catalog | 有，索引待補 |
| L2 | Data | adapters、TWSE/FinMind/TAIFEX、quality、roll、liquidity | 有 |
| L3 | Research & Analysis | strategies、features、backtest、WF、研究 scripts | 有 |
| L4 | Risk | RiskManager、risk limits、kill switch | 有 |
| L5 | Execution | BacktestEngine、LiveEngine、PaperBroker、ShioajiBroker | paper 有；live 未接 |
| L6 | Presentation | CLI、dashboard、Markdown reports | 部分 |
| L7 | Ops / Monitoring | Data Steward、Ops、Risk agents、status/alerts | 有 |
| L8 | Storage | SQLite journal、CSV/JSON、reports | 有 |

## 3. 目錄對照

| 層 | 目錄/檔案 |
|---|---|
| Data adapters | `src/tw_futures/data/`、`src/tw_futures/intel/` |
| Data cache | `data/bars`、`data/twse`、`data/taifex`、`data/finmind*`、`data/asof` |
| Data catalog | `data/catalog/catalog.jsonl`、`src/tw_futures/intel/catalog.py` |
| Strategy | `src/tw_futures/strategy/` |
| Features | `src/tw_futures/features/` |
| Research methods | `src/tw_futures/research/`、`src/tw_futures/engine/backtest.py`、`walkforward.py`、`multi_walkforward.py` |
| Research scripts | `scripts/research_*.py`、`scripts/trend_*.py`、`scripts/*backtest*.py` |
| Research history | `docs/research/`、`reports/agent_research/` |
| Research governance | `docs/research/RESEARCH_OPERATING_SYSTEM.md`、`docs/research/agent/` |
| Risk | `src/tw_futures/risk/`、`config/risk_limits.yaml` |
| Execution | `src/tw_futures/engine/`、`src/tw_futures/broker/`、`src/tw_futures/cli.py` |
| Presentation | `src/tw_futures/dashboard.py`、`src/tw_futures/web/dashboard.html`、`reports/` |
| Ops | `scripts/data_steward.py`、`scripts/ops_monitor.py`、`scripts/risk_manager.py` |
| Storage | `src/tw_futures/storage.py`、`data/journal.sqlite` |

## 4. 三條主要流程

### A. 研究流程

```text
Data → 研究假設 → backtest/WF → PBO/DSR → Red Team → Decision
  → docs/research/agent/FINDINGS.md
  → KNOWLEDGE_GRAPH.json
```

### B. Paper 流程

```text
TAIFEX/TMF → Paper Signal 18:40 → paper_state/daily_log
  → Ops 18:45 → Risk 18:50 → Human
```

### C. Execution 流程（尚未 live）

```text
Signal → RiskManager → Broker
  backtest: PaperBroker
  paper: PaperBroker
  live: ShioajiBroker（未接，需期貨戶/API）
```

## 5. 顯示渲染層現況

有：

- CLI：`python -m tw_futures ...`
- Dashboard：`src/tw_futures/dashboard.py` + HTML/JS
- Markdown 報告：`reports/daily`、`reports/ops`、`reports/risk`、`reports/agent_research`
- 研究報告：`docs/research/`

但目前 dashboard 主要讀：

- `data/status.json`
- SQLite runs/trades/equity
- quality/report

**尚未整合**：

- 最新 research findings
- Knowledge graph
- paper signal/risk 狀態
- Data Steward 狀態
- agent 排程狀態

所以 presentation 層是「部分存在」，不是完整營運面板。

## 6. 研究歷程與結論

已有：

- `docs/research/` 多份研究報告
- `docs/research/agent/FINDINGS.md` 逐輪結果
- `docs/research/agent/DECISIONS.md`
- `docs/research/agent/REVIEWS.md`
- `docs/research/agent/KNOWLEDGE_GRAPH.json`
- `docs/research/RESEARCH_SYNTHESIS.md`
- 索引：`docs/research/INDEX.md`

## 7. 目前主要缺口

1. Dashboard 未整合新的 paper/risk/data/research 狀態
2. 研究 scripts 與 `src/tw_futures/research/` 有些分散
3. Execution Officer 未建立（期貨戶）
4. Compliance / Security 未建立
5. 舊 `docs/ARCHITECTURE.md` 是 v0.1.0，需以本 Map 為入口

## 8. 建議下一步

1. 建「營運 Dashboard v2」：整合 data health、paper、risk、agent、findings
2. 把研究 scripts 的共用邏輯收斂到 `src/tw_futures/research/`
3. 期貨戶核准後建 Execution Officer
4. live 前補 Compliance / Security
