# 研究架構（Research Architecture）

> 日期：2026-11-17 ｜ 版本：1.03.0
> 目的：把研究流程、agent 分工、產出契約與 gate 固定下來，讓研究 agent 可自主運作。

## 1. 原則

1. 單一變數
2. 事前註冊 hypothesis 與成功標準
3. OOS 只跑一次
4. 成本、roll、滑價必計
5. 沒有獨立 review，不得進正式版本
6. 不自動改 config/src，不自動 live
7. 同一面向連續 2 次 NO-GO → 換面向
8. review pending 時，不開新實驗

## 2. 角色

| 角色 | 負責 | 不負責 |
|---|---|---|
| Lead / Human | 資本、風險、live 批准、正式版本 | 不代替 reviewer |
| Research Director | 選題、prioritize、proposal、gate | 不自行 approve |
| Executor | 實作、跑 experiment、輸出 artifacts | 不自行改正式版本 |
| Red Team Reviewer | 獨立審查、PASS/CONDITIONAL/REJECT | 不改研究結果 |
| Knowledge Curator | FINDINGS/BACKLOG/DECISIONS/KG | 不決定 live |
| Data Steward | 資料健康 | 不做策略決策 |
| Risk Manager | paper/研究風控 | 不下單 |
| Ops Monitor | 狀態/告警 | 不改研究 |

## 3. 研究生命週期

```text
G0 Intake
  → G1 Proposal（單一變數、成功標準、失效情境）
  → G2 Execution（IS/OOS、成本、artifacts）
  → G3 Red Team（獨立審查）
  → G4 Robustness / Replication（若需要）
  → G5 Human approval（正式版本）
```

### G0 Intake

- 來源：backlog、KG gap、文獻、使用者問題
- 產出：一句可測試 hypothesis
- 禁止：直接跑回測

### G1 Proposal

必須寫：

- 原始因子 → 替代因子
- 單一變數
- 成功標準（ex-ante）
- 成本假設
- 失效情境
- 過擬合風險

### G2 Execution

- IS/OOS 切開
- OOS 只跑一次
- 成本/roll
- 參數看平原
- 輸出 `run.json`、`metrics.csv`、程式

### G3 Red Team

- 獨立 session
- 檢查 leakage、OOS、成本、LOO、PBO/DSR
- 寫入 `REVIEWS.md`
- PASS / CONDITIONAL / REJECT

### G4 Robustness

- 成本 5/10 bps
- leave-one-market-out
- 參數鄰近
- PBO/DSR
- 必要時 pre-registered replication

### G5 Human approval

- 只有 Lead/人類可批准正式版本
- 研究 agent 只能建議

## 4. 產出契約

```text
reports/agent_research/<date>_<id>/
  run.json
  metrics.csv
  returns.csv
  code or script reference
```

更新：

- `docs/research/agent/FINDINGS.md`
- `BACKLOG.md`
- `DECISIONS.md`
- `REVIEWS.md`
- `KNOWLEDGE_GRAPH.json`

## 4.5 常規驗證 Gate

任何策略進正式版本前，必須跑：

```bash
make validate
```

見 [VALIDATION_GATE.md](VALIDATION_GATE.md)。

## 5. Gate 規則

### 不得開新實驗

- 最新 experiment 尚無 Red Team review
- 最新 review 是 REJECT 且未修正
- 同一變數已連續 2 次 NO-GO

### 不得進正式版本

- 無獨立 review
- 無 robustness
- 成本後不成立
- 單一市場/年份依賴
- 無人類批准

## 6. 目前狀態

```text
Research freeze: 2026-11-17 ~ 2026-11-23
Reason: 等 Red Team 審查 D1 exit5 與近期結果
Next Red Team: 2026-11-23 19:00
```

凍結期間允許：

- 整理文件
- 補 proposal
- 更新 KG
- 不做新回測

## 7. Agent 排程

| Agent | 時間 | 工作 |
|---|---|---|
| Research Agent | 週一 18:00 | 只做 proposal/curation，直到 review 完成 |
| Red Team | 週一 19:00 | 獨立審查 |
| Data Steward | 週一～五 18:30 | 資料健康 |
| Paper Signal | 週一～五 18:40 | paper 目標單 |
| Ops Monitor | 週一～五 18:45 | 狀態 |
| Risk Manager | 週一～五 18:50 | 風控 |

## 8. 交接

研究 agent 完成一輪後，回報：

- 選題
- proposal
- experiment
- review 狀態
- 判定
- KG/backlog 更新
- 下一步

## 9. 結論

> 研究架構的重點不是增加實驗數量，而是讓每個 experiment 都有 proposal、review、decision 與可追溯的 KG。
