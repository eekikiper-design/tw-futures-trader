# 事件紀錄：2026-12-23 夜盤監控中斷

> 級別：S0（複核子代理 2026-12-24 08:05 升級）｜修復：2026-12-24 09:20 復原

## 現象

- Telegram：`🔴 複核失敗｜夜盤監控中斷`。
- `spread_monitor.csv` 停在 2026-12-23 13:44（日盤收盤），整個夜盤（15:00–05:00）無資料。
- `spread_signal.json`：`ts` 停在 13:45、`z`/`spread` = None，但 `heartbeat` 持續新鮮（watchdog 誤判「還活著」）。
- 連帶風險：12/21 進場的做空持倉整夜無停損（-3%）檢查。

## 根因

1. **直接原因**：`monitor_spread.py` 的 TXF 報價源（Shioaji MDC 會話）在 12/23 午後斷線
   （`ShioajiValueError: contracts: transient transport failure: Session error SolClient send request api/v1/data/contracts_version, code: NotReady`，連續 862 次 step error）。
   監控每分鐘拋例外 → 錯誤路徑 `touch_heartbeat("evaluation_failed")` → 只刷新心跳、不寫 z/spread/CSV。
2. **告警盲點（watchdog）**：`health_issue()` 只要 `execution_check.status != "ready"` 就回 `None`（當休市常態）——`evaluation_failed` 與 `market_closed` 不分；且錯誤路徑照刷心跳，心跳 stale 檢查也失效。
3. **復原盲點（keep-alive）**：舊版守衛只檢查 port 8791；monitor 程序掛掉但 web server 活著 → 不重啟。
4. **次要**：`mtwn_quote.py` 的深度發布偶發 `PermissionError`（OneDrive 同步鎖檔），間歇造成 monitor 誤判 `sgx_exchange_depth_unavailable`。

## 修正

| 檔案 | 修正 |
|---|---|
| `scripts/watchdog_spread.py` | `health_issue`：reason ∈ {evaluation_failed, sgx_exchange_depth_unavailable, baseline_unavailable} → 告警 `evaluation_blocked:<reason>`；market_closed 不告警 |
| `src/tw_futures/monitor/shioaji_quote.py` | contracts 查詢失敗 → `_relogin()` 重登一次再試 |
| `scripts/run_monitor_autostart.cmd` | 逐程序守衛（缺誰起誰），不再只賭 8791 |
| `spf-twn/mtwn_quote.py` | `publish()` 對 `PermissionError` 重試（0.5s×1..6 退避） |
| `tests/test_spread_watchdog.py` | 新增 `test_evaluation_failure_is_alerted`（回歸保護） |

## 復原驗證（2026-12-24 09:20）

- kill 全部監控程序 → 手動跑 keep-alive → 深度發布恢復（0 PermissionError）→ `execution_check=ready`、z 恢復計算。
- 測試：`pytest tests/test_spread_watchdog.py tests/test_session.py tests/test_spread_signal.py tests/test_executable_spread.py` → 24 passed。

## 教訓

- **心跳新鮮 ≠ 評估健康**：error path 的 `touch_heartbeat` 與休市共用「blocked」狀態是設計盲點；健康檢查必須看 reason。
- **報價源要能自癒**：Shioaji 會話斷線要有重連，不能讓每分鐘的 fetch 靜默失敗。
- **keep-alive 守衛要覆蓋每個程序**，單一 canary（8791）會漏。
