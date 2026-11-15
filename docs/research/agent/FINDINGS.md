# Agent Research Findings

> 研究 agent 只在此記錄；不直接改正式版本。

## 2026-11-16

### 基線
- multi-market trend ensemble
- 10% vol target
- PBO 10.7%, OOS Sharpe 2.17, MDD -6.6%

### 研究計畫
- 已建立 `docs/research/agent/RESEARCH_PLAN.md`
- 四面向：標的選擇、進場時機、停損、停利/出場
- 優先順序：
  1. B1+B2 lookback 鄰近區間
  2. A1 inverse-vol / risk parity 權重
  3. C2 ATR 停損
- 暫不测：TMF 小資金、固定 RR、TE/新市場、盤中/tick

### 待測
- 等待下一輪研究執行
