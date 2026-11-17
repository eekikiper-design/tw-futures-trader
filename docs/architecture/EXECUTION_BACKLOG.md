# Execution Backlog（剩餘待辦）

> 日期：2026-11-17 ｜ 版本：1.10.0
> 狀態：暫停，等待期貨戶 / 後續接續

## 待辦

| # | 項目 | 依賴 | 狀態 |
|---|---|---|---|
| 1 | margin 資料接回 Risk Manager（保證金容量 → 口數、margin call / kill switch） | 無（程式） | pending |
| 2 | PartFilled 故障注入 | 無 | pending |
| 3 | `restart_decision` 接進 `LiveEngine` 重啟流程 | 期貨 adapter | pending |
| 4 | `client_order_id` 冪等接進 Shioaji adapter | 期貨 API | pending |
| 5 | target-state reconciliation 接進 engine（diff 後只下 delta） | 期貨 adapter | pending |
| 6 | crash recovery auto_resume 接進 engine（resume guard 已就緒） | 期貨 adapter | pending |
| 7 | paper 端到端故障注入（timeout / cancel fail / disconnect / duplicate） | 1,2 | pending |
| 8 | Shioaji simulation smoke test（登入 + TXF 下單） | 期貨戶 + API + 期貨簽署 | blocked |
| 9 | CA + 正式環境 production readiness | 8 | blocked |
| 10 | 第三方執行 / 資安審核 | 8,9 | pending |
| 11 | live go/no-go（人類批准） | 9,10 | blocked |

## 已完成

- OrderState + classify_status
- ResumeGuard（auto_resume / halt / abort）
- OrderRouter idempotency_key 去重
- FaultInjector（drop / timeout）
- paper fill 追蹤（--simulate-fill）
- restart_decision（UNKNOWN/TIMEOUT → HALT）
- crash_recovery_policy = auto_resume（ADR 0003）
- TAIFEX 個股期貨保證金資料層

## 接續方式

從 #1 開始（不需期貨戶），#3–#6 等期貨 adapter，#8 等期貨戶核准。

不要從中跳過做 live。
