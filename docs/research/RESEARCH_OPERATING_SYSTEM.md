# 自主策略研究流程（Research OS）

> 日期：2026-11-16 ｜ 版本：0.75.0
> 目的：自動展開研究廣度與深度、自我迭代，但不自動改正式版本

## 1. 核心原則

1. 先提案，再實驗
2. 一次只改一個獨立變數
3. 事前寫死成功標準
4. 成本、roll、滑價必含
5. IS/OOS 分離，OOS 每系列只跑一次
6. 紅隊獨立審查
7. 所有決策進知識圖譜
8. 正式版本只能由人類/Lead 批准

## 2. 角色

| 角色 | 責任 | 不能做 |
|---|---|---|
| **Research Director** | 選題、審批、排優先序、判定、推動進度 | 不能自己改正式版本 |
| **Executor** | 在隔離目錄跑單一實驗 | 不能改 `config/`、`src/` |
| **Red Team Reviewer** | 查 leakage、過擬合、成本、可重現性 | 不能放行自己參與的實驗 |
| **Knowledge Curator** | 更新 graph、backlog、lessons | 不能修改結果 |
| **Lead / Human** | 正式版本整合、live 決策 | 不能被自動略過 |

## 3. Stage-gated Loop

```text
G0 Intake
   ↓
G1 Proposal（假設、單一變數、成功標準）
   ↓ Director 審批
G2 Execution（隔離目錄）
   ↓
G3 Red Team Review（獨立）
   ↓
G4 Decision（IMPROVEMENT / NEEDS-MORE / NO-GO）
   ↓
G5 Knowledge Graph + Backlog 更新
   ↓
G6 正式版本提案（只有 IMPROVEMENT 才進）
```

### G0 Intake

來源：

- RESEARCH_PLAN 四面向
- FINDINGS 的失敗原因
- 知識圖譜的 gap
- 新資料/新市場

### G1 Proposal

必須含：

- 研究面向（A/B/C/D）
- 原始因子 → 替代因子
- 假設與依據
- 測試矩陣（事前固定）
- 成本假設
- OOS 只用一次
- 成功/失敗標準
- 預期失效情境
- 過擬合風險

### G2 Execution

- 輸出到 `reports/agent_research/<date>_<id>/`
- 不改正式設定
- 記錄所有 trials
- 保存參數、資料快照、程式版本

### G3 Red Team Review

必查：

- 是否有 lookahead / survivorship
- 是否只用單點最佳
- 是否 OOS 調參
- 成本是否含 roll/滑價/稅
- 參數鄰值是否同向
- 是否依賴單一市場/年份
- PBO/DSR 是否合理
- 結果是否可重現

### G4 Decision

- `IMPROVEMENT`：進 G6 提案
- `NEEDS-MORE`：回 backlog，補資料/補測試
- `NO-GO`：歸檔，記錄失敗原因

### G5 Knowledge Graph

每次實驗都新增：

- hypothesis node
- experiment node
- result node
- decision edge
- lessons

### G6 正式版本提案

只有 `IMPROVEMENT` 才能提案；仍須 Lead/人類批准，不能自動 merge/live。

## 4. 自動廣度與深度

### 廣度

當某一面向連續 2 次 `NO-GO`：

- 自動切換到下一個面向
- 或提出鄰近假設

### 深度

當出現 `IMPROVEMENT`：

1. 先做 robustness（鄰值、成本、leave-one-market-out）
2. 再做 replication（另一市場/另一期間）
3. 才進 G6

### 預算

- 每週最多 1 個主要實驗
- 每實驗最多 3 個變數值（避免網格爆炸）
- 超過預算自動延後，不硬跑

## 5. 優先序評分

```text
priority = impact × novelty × data_readiness / (cost × overfit_risk)
```

- impact：可能改善 Sharpe/MDD
- novelty：是否已被測過
- data_readiness：資料是否已在手
- cost：執行成本
- overfit_risk：參數空間大小

## 6. 停止規則

- 同一方向 3 次 `NO-GO` → 封存
- 新資料不足 → 暫停
- 連續 4 週無 `IMPROVEMENT` → 重審整體研究方向
- 不得用無限網格搜索取代假設

## 7. 產出檔案

```text
docs/research/agent/
  RESEARCH_PLAN.md
  BACKLOG.md
  DECISIONS.md
  KNOWLEDGE_GRAPH.json
  REVIEW_CHECKLIST.md
  EXPERIMENT_TEMPLATE.md
  FINDINGS.md
reports/agent_research/<date>_<id>/
```

## 8. 人類護欄

- 不自動下單
- 不自動改 config/src
- 不自動 live
- 所有正式版本變更需 Lead 審批
- paper 與 live 分離


## 延伸

- [研究架構](RESEARCH_ARCHITECTURE.md)
