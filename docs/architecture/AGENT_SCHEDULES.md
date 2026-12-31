# DSH Agent 排程清單

> 換主機或重建 DSH profile 時，依此重建。所有排程 target 為 `new_once`，cwd 為 workspace。

## 價差主線（TXF×TWN，現行）

| Agent | 頻率 | 時間 | 工作 |
|---|---|---|---|
| 複核子代理 | 每天 | 08:05 | 產日報 → `verify_report.py` 複核 → 依 pass/warn/fail 通知（見 `docs/plan/PAPER_DAILY_REPORT.md §六`） |
| 保證金檢核子代理 | 每 30 分 | — | 檢核前先讀 `docs/broker/SINOPAC_FX_MARGIN_RULES.md`，再跑 `scripts/margin_check.py --sor --live`；多幣別約當台幣（正負平衡＋10% 折價）< 安全水位 → Telegram |

排程 prompt 要點：只讀、只寫 `reports/`/`docs/`，不改 config/src、不下單；
Telegram 未設定時在結論註明「未通知」，不得編造。

## 常駐自動化（Windows Task Scheduler，非 DSH 排程）

價差監控 4 程序由 Windows 排程任務 **`tw-futures-monitor`** 維持常駐（PAPER，不下單）：

| 觸發 | 頻率 | 作用 |
|---|---|---|
| 登入 | 一次 | 開機/登入自動啟動 4 程序 |
| 重複 | 每 5 分 | keep-alive：跑 `scripts/run_monitor_autostart.cmd` |

- 啟動器 `scripts/run_monitor_autostart.cmd`（無 pause，**純 ASCII**）流程：`watchdog_spread.py` 健康檢查告警 → **逐程序守衛**（twn_quote/mtwn_quote/monitor_spread/dashboard/8791 各自檢查，缺誰起誰）→ 不再只賭 port 8791（2026-12-24 起；舊版 monitor 掛掉但 8791 活著就不重啟）。
- watchdog `scripts/watchdog_spread.py`：心跳 >5 分鐘 stale（交易時段內）→ Telegram 告警。**2026-12-24 起**：`execution_check.reason` ∈ {evaluation_failed, sgx_exchange_depth_unavailable, baseline_unavailable} → 告警 `evaluation_blocked:<reason>`；`market_closed` 等休市常態不告警（2026-12-23 夜盤中斷教訓：monitor 錯誤路徑會刷新心跳但評估失敗，舊邏輯把非 ready 一律當常態 → 整夜無告警）。
- 監控 `monitor_spread.py` 有接近門檻預警：\|Z\|>1.6 且 flat → Telegram（跨回門檻下才重發）。
- 4 程序：MDC 富台指報價橋接（`spf-twn/twn_quote.py --root TWN`）、價差監控 daemon（`monitor_spread.py --daemon`）、監控網頁 8791（`http.server`）、看板歷史（`publish_dashboard_history.py --watch`）。
- 監控網頁：`http://127.0.0.1:8791/sgx/txf_vs_twn_live.html`。
- 重建方式（換主機）：`Register-ScheduledTask -TaskName tw-futures-monitor`（AtLogOn＋每 5 分重複，執行 `cmd /c scripts\run_monitor_autostart.cmd`，工作目錄 = repo 根）。
- 實盤自動交易：**NO-GO**（四週驗收＋三道鎖＋人核准）。

## 研究軌（封存策略，重啟時再建）

| Agent | 頻率 | 時間 | 工作 |
|---|---|---|---|
| Research Agent | 每週一 | 18:00 | Research OS loop |
| Data Steward | 週一～五 | 18:30 | 資料健康 |
| Paper Signal | 週一～五 | 18:40 | TMF paper 目標單 |
| Ops Monitor | 週一～五 | 18:45 | paper/資料/營運狀態 |
| Risk Manager | 週一～五 | 18:50 | paper 風控 |
| Red Team Reviewer | 每週一 | 19:00 | 獨立研究審查 |

## 研究 Gate

- Red Team 未審查最新 experiment 前，Research Agent 不得開新回測
- 凍結期間只做 proposal、文件、KG curation
- 見 `docs/research/RESEARCH_ARCHITECTURE.md`

## 重建提示

- 所有 agent 都只讀，不改 config/src，不下單
- Research/Red Team 寫入 `docs/research/agent/`
- Data/Ops/Risk/Paper 寫入 `reports/`
- 正式版本只能由 Lead/人類批准
- 價差監控常駐靠 Windows 排程 `tw-futures-monitor`（非 DSH 排程）；DSH 重啟不影響監控程序（孤兒獨立程序），電腦重開機才靠該排程自動拉起
