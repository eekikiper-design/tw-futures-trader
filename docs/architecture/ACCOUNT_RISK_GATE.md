# AccountSnapshot 風控 Gate / 定期對帳

> 日期：2026-11-13 ｜ 版本：0.27.0

## 1. Gate 規則

`RiskManager.check_account(snapshot)` 會依序檢查：

| 條件 | 預設 | 行為 |
|---|---|---|
| `margin_call > 0` | 開啟 | 阻擋新進場 |
| `risk_indicator < account_risk_indicator_halt` | 0=停用 | 阻擋新進場 |
| `available_margin <= account_min_available_margin` | 0 | 阻擋新進場 |
| `snapshot.stale` | `account_block_on_stale: true` | 阻擋新進場 |

**只阻擋新進場，不自動平倉，也不改 `RiskManager.halted`（單日虧損）。**
既有部位的停損/停利/策略 exit 仍可執行。

## 2. 設定

`config.yaml`：

```yaml
risk:
  account_reconcile_sec: 60
  account_block_on_stale: true
  account_halt_on_margin_call: true
  account_risk_indicator_halt: 0
  account_min_available_margin: 0
```

- `account_reconcile_sec: 0` 可停用定期對帳。
- `account_risk_indicator_halt` 預設 0（停用），避免在未確認券商風險指標單位前誤擋。
- `account_block_on_stale: true`：`local_fallback` 或 snapshot 過期時寧可阻擋新倉。

## 3. LiveEngine 整合

- 每 5 秒 `_update_account_risk()`：讀 `broker.account_snapshot()`（5 秒 TTL）。
- 每 `account_reconcile_sec`：
  - `broker.sync_positions()`（若 broker 支援）
  - `session.reconcile_orders()`（若 session 支援）
  - `broker.account_snapshot(force=True)`
- `_handle_bar()`：`account_halted` 時只允許 exit，不允許 buy/sell。
- `status.json` 新增：

```json
"account_gate": {"halted": false, "reason": ""}
```

- `sync_positions()` 會保留同 qty 本地部位的 `stop_price / take_profit_price / opened_ts / entry_fees / entry_tax`，避免定期對帳抹掉停損。

## 4. 驗證

- `test_account_gate_blocks_margin_call_and_stale`
- `test_live_engine_blocks_entry_when_account_gate_halts`
- 全測試 **126 passed**

## 5. 尚未做

- 部位數量與本地不一致時，尚未自動 halt + Telegram（目前 sync 會以券商為準）
- `risk_indicator` 的實際單位/門檻尚未用真實帳戶驗證
- `margin_call` 尚未自動平倉（刻意保留人工決策）
- 尚未用真實 simulation 驗證 margin/positions
