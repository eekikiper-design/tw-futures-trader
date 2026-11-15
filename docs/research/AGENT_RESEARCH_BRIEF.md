# 策略研究 Agent 工作說明

> 目的：持續測試能否改善目前最佳版本，但不破壞正式設定。
> 更新：2026-11-16

## 1. 目前 baseline

- 策略：multi-lookback trend ensemble
- 成分：Donchian 55/20、TSMOM 63、TSMOM 126、MA 20/60
- 多市場：TX + TF + XIF + GTF；TMF 小資金 paper
- 波動目標：10%（多市場）、10%（TMF）
- 成本：2 bps + roll cost

## 2. Phase 0：先提案，再測試

研究 agent 必須先讀並維護：

```text
docs/research/agent/RESEARCH_PLAN.md
```

沒有完整研究計畫，不得直接跑回測。

計畫必須把研究拆成四個獨立面向：

1. 標的選擇
2. 進場時機
3. 停損方式
4. 停利或出場時機

每個面向都要有「原始因子 → 替代因子」、研究依據、測試矩陣、失效情境、成功標準、過擬合風險。

## 3. 可測試方向

1. Lookback 鄰近區間（不是單點最佳化）
2. 波動率目標與部位縮放
3. 趨勢過濾（波動 regime、breadth、ATR）
4. 多市場權重（等權 / inverse vol / risk parity）
5. TMF / MTX 小資金版本
6. 成本、roll、滑價敏感度
7. 交易頻率與 rebalance 方式
8. 其他期貨市場（TE/TF/XIF/GTF/TMF）

## 4. 禁止事項

- 不得直接改 `config/` 或 `src/` 正式設定
- 不得只報「全期最佳」
- 不得用同一段資料調參又宣稱 OOS
- 不得忽略交易成本
- 不得因為回測差就放寬停損硬拗
- 小樣本（<100 筆交易）不得宣稱有效

## 5. 成功標準

要標記為 `IMPROVEMENT`，至少符合：

1. OOS Sharpe 提升，且 MDD 不變差
2. 或 MDD 明顯下降，且 OOS 報酬沒有大幅惡化
3. walk-forward 參數穩定
4. 成本提高後仍成立
5. 不依賴單一市場/單一年份

## 6. 輸出

只寫入：

```text
docs/research/agent/FINDINGS.md
reports/agent_research/
```

每次更新：

- 測試假設
- 參數
- IS/OOS 結果
- 成本
- 是否 IMPROVEMENT
- 是否建議進入正式版本

## 7. 回報格式

```markdown
## YYYY-MM-DD

### 假設
...
### 結果
...
### 判定
IMPROVEMENT / NO-GO / NEEDS-MORE
### 建議
...
```
