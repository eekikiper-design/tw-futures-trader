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

## 2026-11-16 ｜ B1/B2 進場 lookback 鄰近

### 假設（ex-ante）
- B1：MA 慢線 60 不是單點最佳；80/100/120 應有平原。
- B2：TSMOM lookback 63/126 不是單點最佳；42/84、105/147 應有平原。

### 設定
- Portfolio：TX+TF+XIF+GTF；每市場 15% vol target；組合 10%；scale≤1。
- 其餘訊號、成本、roll、rebalance 凍結。
- 成本 2 bps；roll-adjusted。
- IS 2015–2021；OOS 2022–2026（本輪只跑一次）。

### 結果
| 變數 | 值 | IS Sharpe | OOS CAGR | OOS Sharpe | OOS MDD |
|---|---:|---:|---:|---:|---:|
| MA slow | 60（baseline） | 2.236 | 16.22% | 1.972 | -6.60% |
| MA slow | 80 | 2.194 | 16.67% | 2.007 | -6.79% |
| MA slow | 100 | 2.250 | 16.45% | 1.976 | -6.63% |
| MA slow | 120 | 2.237 | 16.60% | 1.987 | -7.35% |
| TSMOM63 | 42 | 2.312 | 17.21% | 2.083 | -6.16% |
| TSMOM63 | 63（baseline） | 2.236 | 16.22% | 1.972 | -6.60% |
| TSMOM63 | 84 | 2.084 | 16.66% | 2.039 | -5.28% |
| TSMOM126 | 105 | 2.256 | 15.74% | 1.894 | -7.07% |
| TSMOM126 | 126（baseline） | 2.236 | 16.22% | 1.972 | -6.60% |
| TSMOM126 | 147 | 2.204 | 15.04% | 1.841 | -6.99% |

### 紅隊檢查
- 無 lookahead：訊號 shift 1 日。
- OOS 只跑一次。
- 成本/roll 已計。
- 尚未做 leave-one-market-out、10 bps 成本、PBO。
- 自審（self-review），下一輪需獨立 reviewer。

### 判定
- **B1 NO-GO**：MA80 OOS 僅 +0.034 Sharpe，MDD 變差；MA100/120 無平原。
- **B2 NEEDS-MORE**：TSMOM63=42 OOS +0.111 Sharpe、MDD +0.44pp，方向對但未達 +0.15 門檻。
- TSMOM126 鄰值全面變差，NO-GO。

### 建議
- 下一輪先测 B2=42 的 robustness：10 bps 成本、leave-one-market-out、PBO。
- 若 robustness 通過，才進 A1/C2。


## 2026-11-16 ｜ 新因子提案：現貨量能／法人流

### 問題
特定股票指數期貨的進出場，是否應看現貨市場成交量／法人進出比例，而不是只看期貨市場？

### 初步判斷
- 指數期貨（TX/TF/XIF/GTF）：期貨價格發現通常較快，現貨量能/法人流適合當 confirmation，不建議直接取代期貨訊號。
- 個股期貨：現貨流動性與法人流比期貨更重要；期貨 volume/OI/basis 為輔。
- 「正相關」不能直接假設：成交量在漲跌都可能放大；法人買賣超比例才較有方向性。
- 需測 lead-lag 與增量 alpha，不能只看同期相關。

### 研究設計
- 因子：現貨 turnover z-score、breadth、外資/投信淨買超比例、期貨 volume/OI/basis。
- 測試：同期相關 → lead-lag → 加入 ensemble 的 confirmation filter → IS/OOS → 成本。
- 只用公布的落後資料，訊號 shift 1 日。
- 先测 B6，不直接改正式版本。

### 判定
尚未實驗，列入 backlog B6。
