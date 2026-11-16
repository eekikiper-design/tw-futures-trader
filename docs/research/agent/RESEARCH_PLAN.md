# 策略研究計畫：Trend Ensemble 四面向

> 2026-11-16 ｜ 本輪只提計畫：不跑回測、不改 `config/`、`src/`、不動正式版本
> Baseline：DC 55/20 ＋ TSMOM 63/126 ＋ MA 20/60 等權；TX+TF+XIF+GTF 每市場 15% vol target、組合 10%、scale≤1、pos∈[-1,1]；2 bps ＋ roll 2 bp。OOS（2022–2026）Sharpe 2.17、MDD -6.6%、PBO 10.7%、DSR≈1.0

## 1. 研究原則

1. 先寫假設與成功標準，再跑；跑完不得改門檻。
2. 一次只改一個面向的一個變數；其餘訊號、vol target、rebalance、成本、roll 凍結。
3. IS 2015–2021；OOS 2022–2026 每系列只跑一次；選參數只用 IS／walk-forward。
4. 一律含成本：50 TWD/邊 ＋ 2 bps 稅 ＋ 1 tick 滑價 ＋ 2 bp roll；另做 2/5/10 bps 與 roll 0–5 bp 敏感度。
5. 不用同段資料調參再宣稱 OOS；所有 trials 記錄，供 PBO／DSR。
6. 看參數平原（±1 鄰格同向），不看單點最佳。
7. 交易 <100 筆、樣本 <3 年、或僅單一市場貢獻 → 不得宣稱有效。

## 2. 四面向

### A. 標的選擇

**假設**：baseline 的風險調整報酬部分來自「事後挑中的四市場」；改為規則化權重與可交易性約束後仍成立。
**依據**：PORTFOLIO_VALIDATION 明列未修正 market selection bias；四市場皆台股指數期貨、相關性高，等權不等風險；1M 資金下 TX 一口名目約 1,050 萬，最小口數使帳面權重失真。

| ID | 變數 | 原本 → 替代 |
|---|---|---|
| A1 | 權重 | 等權 → inverse-vol(20d) → risk parity(60d) |
| A2 | 市場子集 | all4 → 去 GTF → 去 XIF → TX+TF |
| A3 | contract size | 理論權重 → 口數四捨五入後實際權重（1M 資金，MTX/TMF） |
| A4 | 流動性 | 無 filter → 20 日均量低於橫斷面 20 百分位不加倉 |

TMF 歷史僅 2024-07 起 558 日、28 次 roll，不進主結論，只 paper 追蹤。
**失效情境**：2024 後相關性升高使分散失效；inverse-vol 在高波動期降低曝險、錯過 2020 型反彈；1M 資金口數四捨五入使實際 vol 偏離目標。
**成功標準**：OOS Sharpe ≥2.17、MDD 不差於 -7.5%，且 leave-one-market-out 後仍 ≥2.0。
**過擬合風險**：子集屬 selection bias 最高項；A2 只能依規則（上市日、流動性）排除，不得依回測排名刪市場；全部 trials 計入 PBO。

### B. 進場時機

**假設**：edge 來自多 lookback 的趨勢持續性，而非 55/63/126/60 這些特定數值；慢速訊號與廣度過濾可再改善。
**依據**：TREND_ENSEMBLE 顯示單一趨勢不強、多尺度 ensemble 才有效；FINDINGS 首位待測即 lookback 鄰近區間。

| ID | 變數 | 原本 → 替代 |
|---|---|---|
| B1 | MA 慢線 | 60 → 80/100/120（快線 20 固定） |
| B2 | TSMOM | 63 → 42/63/84；126 → 105/126/147 |
| B3 | DC 進場 | 55 → 40/55/70（出場 20 固定） |
| B4 | 廣度 | 無 → 4 市場同向 ≥3 給足部位、≤2 折半 |
| B5 | regime filter | 無 → 20d vol >80 百分位時訊號減半（不改 vol target） |
| B6 | 現貨 confirmation | 純期貨訊號 → 加入現貨量能/法人流 confirmation（僅 filter，不直接取代期貨訊號） |

**失效情境**：快 lookback 在高波動段有效但 2015–2018 震盪段失效；breadth 在四市場同步下跌時延遲出場（2020、2022）；filter 只是把 2022 虧損挪到 2020。B6 若用現貨量能/法人流，需注意資料公布時間與 lookahead，且可能只是同期相關而非預測。
**成功標準**：WF 4 折中 ≥3 折 test Sharpe 勝 baseline 同折；OOS Sharpe +0.15 且 MDD 不變差；10 bps 成本後仍成立。
**過擬合風險**：網格本身即多重測試；每變數 ≤4 值、須平原、trials 計入 DSR。

### C. 停損

**假設**：vol-target 每日 rebalance 已有部分風險控制，但趨勢反轉仍靠訊號翻轉才出場；ATR 停損可縮短尾部。
**依據**：舊版 20/2 MTX 上 trailing 12% 使 OOS Sharpe 0.53→1.07、MDD -45.8%→-20.4%；但 PHASE1/2 顯示停損救不了沒有 edge 的進場 → 本面向只做風險控制。
**事先固定規則**：觸發後次日開盤平倉、冷卻 5 日，冷卻後訊號仍同向才恢復原部位（避免把 re-entry 當自由參數）。

| ID | 變數 | 原本 → 替代 |
|---|---|---|
| C1 | 無停損（對照） | baseline |
| C2 | ATR 停損 | 無 → 2/3/4 × ATR20（自進場價） |
| C3 | 固定 % | 無 → 8/10/12% |
| C4 | trailing | 無 → ATR×4/×5 或 12% 峰值回撤 |
| C5 | 時間停損 | 無 → 40 日未創新高出場 |

**失效情境**：日線 rebalance 下停損常事後才觸發，只增加換手成本；跳空使 ATR 停損失效；停損與 vol target 重複計風險，實際曝險低於目標。
**成功標準**：MDD 改善 ≥1pp 且 Sharpe 不降 >0.05（成本後）；或 Sharpe +0.15。
**過擬合風險**：路徑相依＋冷卻期易共同調參；冷卻期固定、每類 ≤3 值、用 ATR 而非點數設定。

### D. 停利／出場

**假設**：結構性出場（DC 20、MA cross）比停利目標更能保留趨勢右尾；trailing／regime 出場可降低回吐。
**依據**：趨勢策略正偏態、右尾是主要報酬來源；EXIT_AND_SHORT_EVAL／PHASE2 顯示固定 RR 與 max hold 對報酬多為負向；DC 20 出場未經鄰近測試。

| ID | 變數 | 原本 → 替代 |
|---|---|---|
| D1 | DC 出場 | 20 → 10/20/30/40（進場 55 固定） |
| D2 | trailing 出場 | 無 → 12% 或 ATR×4 峰值回撤 |
| D3 | 時間出場 | 無 → 持有 60/120 日強制平倉 |
| D4 | regime 出場 | 無 → 20d vol >90 百分位或 breadth ≤1/4 清倉 |

**不測 D5 固定 RR**：既有證據已否決，且與 C 混淆。
**失效情境**：快速出場把趨勢單切成小賺（2016–2017、2024–2025）；regime 出場用當期波動判斷，易在低點清倉（2020-03、2022-10）。
**成功標準**：OOS Sharpe 不降且 MDD 改善 ≥1pp；或 MDD 不變而 Sharpe +0.15；2020、2022 兩壓力窗皆不惡化。
**過擬合風險**：與 C 同源，須待 C 定案；regime 百分位只測 80/90 兩檔，不做連續搜尋。

## 3. 優先順序

**先測（依序）**
1. B1＋B2 lookback 鄰近：不改結構、成本最低，先驗證 baseline edge 是否參數敏感（FINDINGS 第一順位）。
2. A1 權重法：處理已明列的 selection bias 與相關性集中，免新資料，可與 B 並行（不同 config 軸）。
3. C2 ATR 停損：唯一有舊版正向證據且直接影響 MDD；須待 B／A 定案，避免把訊號問題誤判為風險控制問題。

**先不測**
- TMF 小資金（558 日、28 roll，樣本不足；只 paper 追蹤）
- D5 固定 RR、TE／新市場（PBO 高、資料未建）
- 盤中／tick 級與 rebalance 頻率（屬另一研究線，會混淆變數）

## 4. 報告格式與判定

每次實驗寫入 `docs/research/agent/FINDINGS.md`，明細放 `reports/agent_research/<date>_<ID>/`：

```text
## YYYY-MM-DD ｜ <ID> <面向>:<變數>
### 假設（ex-ante）
### 設定：baseline 對照 ＋ 單一變數（列出全部值與凍結項）
### IS / WF：參數 × IS Sharpe / 4 折 test Sharpe
### OOS 2022–2026（僅一次）
### 成本：2/5/10 bps、roll 0–5 bp
### 穩健性：鄰值同向？leave-one-market-out？單一年份依賴？
### 判定 ＋ 建議
```

**判定**
- **IMPROVEMENT**：OOS Sharpe ≥ baseline+0.15（或 MDD 改善 ≥1pp 且 Sharpe 不降 >0.05）、鄰值 ≥80% 同向、4 折中 ≥3 折勝、10 bps 成本後仍成立、非單一市場／年份貢獻、trades ≥100。→ 提正式版本審查，不自行改 config。
- **NEEDS-MORE**：方向一致但未達門檻，或樣本不足、僅單一壓力窗；延長資料或 paper 觀察。
- **NO-GO**：OOS 惡化、僅單點最佳、成本後消失、PBO >30%。歸檔並記錄失敗原因。

## 5. 不變條件

凍結：訊號定義、vol target 10%、scale≤1、pos∈[-1,1]、每日 rebalance、shift 1 日、成本假設、資料至 2026-11-13。任一實驗不得同時改兩項以上。
