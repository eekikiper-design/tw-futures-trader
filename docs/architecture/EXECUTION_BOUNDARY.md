# Execution Boundary（Phase 5）

> 日期：2026-11-16 ｜ 版本：0.98.0

## 1. 目的

把「訊號 → 風控 → 下單」的執行邊界固定下來，讓 paper/live 共用同一個介面；但 Phase 5 只實作 paper，live 明確禁用。

## 2. 元件

```text
src/tw_futures/execution/
├── models.py       # OrderIntent / ExecutionReport
├── kill_switch.py  # 檔案式 KILL_SWITCH
├── router.py       # OrderRouter（paper only）
└── officer.py      # ExecutionOfficer（kill switch → router → reconcile）
```

## 3. 流程

```text
OrderIntent
  → ExecutionOfficer.submit()
      → kill switch check
      → OrderRouter.submit()
          → PaperBroker.place_market_order()
  → ExecutionReport
  → reconcile(expected)
```

## 4. 安全規則

- `mode != "paper"` → `LiveTradingDisabled`
- `KILL_SWITCH` 存在 → 阻擋所有新單
- 沒有券商 API 呼叫
- 沒有真單
- 沒有自動 live

## 5. 使用

```python
from tw_futures.execution import ExecutionOfficer, KillSwitch, OrderIntent, OrderRouter
from tw_futures.models import Side

officer = ExecutionOfficer(OrderRouter(paper_broker, mode="paper"), KillSwitch())
report = officer.submit(OrderIntent("TMF", Side.SELL, 1), spec, ref_price=36327)
```

## 6. 目前限制

- live adapter 尚未實作
- 尚未接 Shioaji 下單/回報
- reconciliation 只做 position qty 比對
- 需要期貨戶與 API 才能進 live

## 6.5 Order state / resume

- `execution/order_state.py`：OrderState、classify_status
- `execution/resume.py`：ResumeGuard（fail-closed）

## 7. 失敗處理

見 [Execution Failure Handling](EXECUTION_FAILURE_HANDLING.md)。

## 8. 下一步

- 等期貨戶核准
- 建 `ShioajiBrokerAdapter`
- 加 order/fill reconciliation
- 加 pre-trade risk gate
- 第三方執行/安全審核
