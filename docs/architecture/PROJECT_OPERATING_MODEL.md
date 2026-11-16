# 專案營運模型：知識層到執行層

> 日期：2026-11-16 ｜ 版本：0.77.0
> 目的：確保策略研究、資料、風控、執行、監控、合規沒有缺漏 agent

## 1. 我在本專案的角色

Lead agent 不只「找策略、寫自動交易」，還負責：

1. 研究治理：Research OS、backlog、decision、knowledge graph
2. 資料工程：TAIFEX / TWSE / FinMind、mapping、roll、流動性
3. 策略研究：訊號、portfolio、IS/OOS/WF/PBO/DSR
4. 風控：vol target、曝險、MDD、margin、kill switch
5. 執行工程：paper、order router、broker adapter、reconciliation
6. 監控運維：status、dashboard、alert、log
7. 合規安全：secret、license、audit
8. 人類決策介面：live 前必經審批

## 2. 分層架構

```text
L0 人類治理 / 資本決策
L1 知識層（Research OS / Knowledge Graph / Data Catalog）
L2 資料層（Sources / Adapters / Quality / Contract & Roll）
L3 研究層（Signals / Portfolio / Backtest / Validation）
L4 風控層（Limits / Margin / Exposure / Kill Switch）
L5 執行層（Paper / Order Router / Broker / Reconciliation）
L6 監控層（Dashboard / Alerts / Daily Report）
L7 合規安全層（Secrets / License / Audit）
```

## 3. Agent 覆蓋表

| 層級 | 角色 | 狀態 | 備註 |
|---|---|---|---|
| L0 | 人類決策者 | 你 | 資本、live、風險偏好 |
| L1 | Research Director | 已有排程 | 每週選題/審批 |
| L1 | Research Executor | 排程內執行 | 隔離目錄 |
| L1 | Red Team Reviewer | **已建立排程** | 每週一 19:00 獨立審查 |
| L1 | Knowledge Curator | 排程內 | graph/backlog |
| L2 | Data Steward | **已建立排程** | 每日資料健康檢查 |
| L3 | Quant Researcher | 部分 | Lead + 排程 agent |
| L4 | Risk Manager | **已建立排程** | 每日 18:50 paper 風控 |
| L3 | Paper Signal | **已建立排程（18:40）** | TMF 目標單，不下單 |
| L5 | Execution Officer | **缺漏** | 目前只有 paper 腳本 |
| L5 | Broker Adapter | **未接** | 無 futures account |
| L6 | Ops Monitor | **已建立排程** | 每日 paper/data 狀態 |
| L7 | Compliance / Security | **缺漏** | secret/license/audit |

## 4. 缺漏與優先補齊

### P0：Data Steward（可立即做）

- 每日檢查 TAIFEX / FinMind 更新
- mapping 245/272 是否失效
- roll 日期、OI、流動性
- 資料缺漏告警
- 輸出 `reports/data_health/`

### P0：Ops Monitor（可立即做）

- 每日 paper state
- equity / drawdown / exposure
- 資料/訊號異常
- 輸出 dashboard / daily report

### P1：Risk Manager agent（paper 階段）

- pre-trade：vol target、gross、margin、contract limit
- post-trade：MDD、集中度、kill switch
- 不接 live 前也要有 paper 風控

### P1：Red Team Reviewer（獨立）

- 每輪研究由獨立 agent 審查
- 不能自我放行
- 檢查 leakage / PBO / 成本 / 可重現

### P2：Execution Officer（需帳戶）

- 券商/期貨 API
- order router
- fill/reconciliation
- 目前 blocked：無 futures account

### P2：Compliance / Security

- `.env` secret 掃描
- 資料授權
- audit log
- live 前必要

## 5. 需要你決策的事

| 決策 | 選項 | 影響 |
|---|---|---|
| 資本規模 | 1M / 10M / 更多 | 能否交易 TX/XIF |
| 風險上限 | MDD 5% / 10% / 20% | vol target 與部位 |
| 交易市場 | TMF / MTX / 多市場 | 契約規模與流動性 |
| Paper 期間 | 1 / 3 / 6 個月 | live 門檻 |
| 券商/期貨戶 | 永豐 Shioaji / 其他 | 執行層 |
| 資料授權 | FinMind 非商業 / 商業 | 正式產品 |
| Live 批准 | 你 / 投資人 | 法遵與責任 |

## 6. 建議的最小 agent 團隊

```text
Human / Lead
 ├─ Research Director（每週）
 │   ├─ Executor
 │   └─ Red Team Reviewer（獨立）
 ├─ Data Steward（每日）
 ├─ Ops Monitor（每日）
 └─ Risk Manager（paper 每日）
```

Execution Officer 等期貨戶與 live 批准後再加。

## 7. 我的建議

- 先補 **Data Steward + Ops Monitor**：這兩者不需要券商帳戶，現在就能做。
- Risk Manager 先做 paper 版。
- Red Team Reviewer 每輪研究獨立。
- Execution / Compliance 等 live 前再補齊。
- 不建議現在就做全自動 live；目前仍 paper only。

## 8. 人類護欄

- 不自動下單
- 不自動改 config/src
- 不自動 live
- 所有正式版本由 Lead/人類批准
