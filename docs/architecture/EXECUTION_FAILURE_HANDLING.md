# 執行失敗與再進／出場機制

> 日期：2026-11-17 ｜ 版本：1.06.0
> 範圍：paper 與 live 執行層的下單失敗、斷線、部分成交、重複送單、crash recovery

## 1. 目前已有

| 機制 | 位置 | 說明 |
|---|---|---|
| Runner Lock | `src/tw_futures/runner.py` | 避免重複啟動同一個 paper/live process |
| Kill Switch | `engine/live.py` | 偵測到檔案即 flatten + 停止 |
| 市價單轉 IOC 限價 | `broker/shioaji.py` | 期交所不接受 MKT+ROD；用可成交限價 + IOC |
| 委託逾時 | `broker/shioaji.py:_wait_for` | `order_timeout_sec` 內輪詢 status；逾時 cancel |
| 只計實際成交 | `broker/shioaji.py:_trade_to_fill` | 用 deal_quantity/deals，不用 requested_qty 猜 |
| 資料品質 halt | `engine/live.py` | stream critical → 阻擋新進場、允許出場 |
| 定期對帳 | `engine/live.py:_reconcile_account` | sync_positions + reconcile_orders + 帳戶風控 |
| 收盤強制平倉 | `engine/live.py:_on_idle` | session close 時 flatten |
| 緊急停止 | `engine/live.py:_emergency_stop` | 通知 + flatten + 停引擎 |
| 帳戶風控 gate | `engine/live.py:_update_account_risk` | margin call / risk indicator / stale |

## 2. 目前缺口

### G1：Crash recovery 沒有明確策略

- process 掛掉時，broker 部位仍在
- 重啟只 `sync_positions` 同步，但沒有「自動接回目標 vs 人工確認」的政策
- 可能出現「重啟後策略沿用舊 signal 意外下單」

### G2：cancel 失敗後的「不確定成交」

- `_wait_for` 逾時 cancel 失敗時，只 log「請人工確認」
- 沒有把該 order 標為 `UNKNOWN` 並暫停後續下單的強制門

### G3：client_order_id 未用於冪等

- `OrderIntent.idempotency_key` 已定義，但 Shioaji adapter 尚未接
- 斷線重送若用新 id，可能重複下單

### G4：沒有自動 re-entry

- 現在靠「下一根 bar 重新算 target 並 diff」隱含重進場
- 沒有明確的 target-state reconciliation 流程

### G5：paper fill 未追蹤

- 每日 paper 只記 target，沒有 fill / 再進出場的成交紀錄
- 無法用 paper 驗證失敗與 re-entry 情境

## 3. 建議機制

### 3.1 Order state machine

```text
PENDING
 → SUBMITTED
 → FILLED / PARTIALLY_FILLED / CANCELLED / REJECTED / TIMEOUT / UNKNOWN
```

- `UNKNOWN` = 斷線/cancel 失敗後無法確認
- 進入 `UNKNOWN` → 禁止自動重送 → 先 query → 仍未知 → 人工確認

### 3.2 Idempotency

- 每個 intent 帶 `client_order_id`（冪等鍵）
- 重送同一 id；broker 端去重
- 斷線後先 `update_status / sync_positions`，不盲目重送

### 3.3 Target-state reconciliation

```text
desired_position = strategy target（依最新資料）
actual_position  = broker sync_positions
delta = desired - actual
只下 delta 單（可多筆：先平反向，再開目標向）
```

- 重啟時先 reconcile，再依政策 resume / abort

### 3.4 Fail-safe 階層

```text
L1 資料/特徵 critical → 阻擋新進場、允許出場
L2 帳戶風控 breach → 阻擋新進場
L3 收盤 → flatten
L4 KILL_SWITCH / emergency → flatten + 停止
L5 crash recovery → 依 policy（見 3.5）
```

### 3.5 Crash recovery policy（已決策：B 自動 resume）

| 選項 | 行為 | 決策 |
|---|---|---|
| A. 手動確認 | 重啟只 reconcile，等人工 | 需即時通訊，不採用 |
| B. 自動 resume | 重啟 reconcile 後接回 target | **採用（fail-closed）** |
| C. 自動 flatten | 重啟先平倉 | 不採用 |

**B 的 guardrail（`src/tw_futures/execution/resume.py`）：**

```text
resume 前必須全部成立：
  data_fresh
  kill_switch 未啟動
  account_risk_ok
  unknown_orders == 0
  in_session
```

任一不成立 → `HALT`（暫停交易，不盲目接回）。
`policy=manual` → `ABORT`。

見 ADR 0003。

### 3.6 Paper 故障注入

在 paper 階段用 script 模擬：

- 下單 timeout
- cancel 失敗
- 部分成交
- 斷線重啟
- 重複送單

驗證 state machine 與 reconcile 正確後，才接 live。

## 4. 目前狀態

```text
live: 未接（無期貨戶）
paper: 有 target，無 fill 追蹤
execution boundary: Phase 5 paper-only 已建
failure handling: 有部分，缺 state machine + idempotency + crash policy
```

## 5. 已實作

- `src/tw_futures/execution/order_state.py`：`OrderState` + `classify_status`
- `src/tw_futures/execution/resume.py`：`ResumeGuard`（auto_resume / halt / abort）
- `src/tw_futures/execution/router.py`：`idempotency_key` 去重
- `src/tw_futures/execution/faults.py`：`FaultInjector`（drop / timeout）
- `src/tw_futures/execution/restart.py`：`restart_decision`（UNKNOWN/TIMEOUT → HALT）
- `scripts/paper_daily.py --simulate-fill`：paper fill 追蹤 + `reports/paper/fills.jsonl`
- `config/execution.yaml`：`crash_recovery_policy: auto_resume`
- `config/project.yaml` 已 include execution

## 6. 下一步

1. Shioaji adapter 接 `client_order_id` 冪等
2. 重啟流程接 `ResumeGuard`（先 sync/reconcile → 判定 → diff 下單）
3. paper 故障注入測試（timeout / cancel fail / 斷線 / 重複送單）
4. live 前由 Red Team + 第三方執行審核
