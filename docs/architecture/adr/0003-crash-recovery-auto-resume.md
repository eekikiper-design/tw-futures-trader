# ADR 0003：Crash Recovery 採 Auto Resume（fail-closed）

- 狀態：Accepted
- 日期：2026-11-17
- 決策者：專案負責人

## 背景

- 使用者不會一直在電腦前，無法採用手動確認（選項 A）
- 需有即時通訊確認才能採 A
- 因此採用選項 B：自動 resume

## 決策

`crash_recovery_policy = auto_resume`

重啟時：

1. 先 `sync_positions` + `reconcile_orders`
2. 檢查 kill switch、資料新鮮度、帳戶風控、有無 UNKNOWN 委託、是否在交易時段
3. 全部安全 → 依最新資料重算 target，diff 後只下 delta 單
4. 任一不安全 → 暫停交易（fail-closed），不盲目接回

## 理由

- 無人值守，手動確認不可行
- 但自動 resume 不能變成「無條件重進場」
- 用 pre-conditions 降低斷線後行情劇變或重複下單的風險

## 後果

- 需實作 `ResumeGuard`：條件判定 + `OrderState.UNKNOWN` 處理
- 需接 `client_order_id` 冪等
- 若 UNKNOWN 委託無法清除 → 不 resume，改為 halt + 通知
- live 前須通過 paper 故障注入測試

## 替代方案

- A 手動確認：需要即時通訊，目前不採用
- C 自動 flatten：可能平在不利價，且違反 trend 持倉邏輯，不採用
