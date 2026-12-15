# DSH Agent 排程清單

> 換主機或重建 DSH profile 時，依此重建。所有排程 target 為 `new_once`，cwd 為 workspace。

## 價差主線（TXF×TWN，現行）

| Agent | 頻率 | 時間 | 工作 |
|---|---|---|---|
| 複核子代理 | 每天 | 08:05 | 產日報 → `verify_report.py` 複核 → 依 pass/warn/fail 通知（見 `docs/plan/PAPER_DAILY_REPORT.md §六`） |

排程 prompt 要點：只讀、只寫 `reports/`/`docs/`，不改 config/src、不下單；
Telegram 未設定時在結論註明「未通知」，不得編造。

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
