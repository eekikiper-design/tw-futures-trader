> ⚠️ **本文件含 2026-11-18 以前的績效數字，已因全域 1 日 lookahead 失效。**
> 修正後結果見 [LOOKAHEAD_BUG.md](LOOKAHEAD_BUG.md) 與 [CORRECTED_EXPERIMENTS.md](CORRECTED_EXPERIMENTS.md)。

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

## 2026-11-16 ｜ B2=42 robustness

### 設定
- 只改 TSMOM63 → 42；其餘凍結
- 成本 2/5/10 bps
- leave-one-market-out
- 分年 OOS

### 結果
| 測試 | OOS CAGR | OOS Sharpe | OOS MDD |
|---|---:|---:|---:|
| t42, 2 bps | 17.21% | 2.083 | -6.16% |
| t42, 5 bps | 16.63% | 2.021 | -6.38% |
| t42, 10 bps | 15.68% | 1.917 | -6.76% |
| t63, 2 bps（baseline） | 16.22% | 1.972 | -6.60% |
| t63, 10 bps | 14.88% | 1.824 | -6.95% |

Leave-one-market-out（t42, 2 bps）：

| 移除 | OOS CAGR | OOS Sharpe |
|---|---:|---:|
| TX | 15.75% | 1.953 |
| TF | 16.93% | 1.923 |
| XIF | 17.70% | 2.023 |
| GTF | 18.09% | 2.094 |

分年 OOS：2022 +6.5%、2023 +17.6%、2024 +16.2%、2025 +20.3%、2026 +19.9%。

### 紅隊檢查
- 成本 2/5/10 都優於 baseline 同成本
- 但未達 +0.15 Sharpe 門檻
- leave-one-out 拿掉 TX 或 TF 就低於 baseline
- 效果依賴 TX/TF
- 尚未 PBO/DSR

### 判定
**NO-GO**

- 方向一致但幅度不足
- 依賴 TX/TF
- 不進正式版本

### 建議
- 保留觀察，不採納
- 下一輪测 A1 inverse-vol/risk parity 或 B6 現貨 confirmation
- 不調更多 TSMOM 參數

## 2026-11-16 ｜ A1 權重法

### 設定
- 只改市場權重；訊號、vol target、成本、roll 凍結。
- 等權 vs inverse-vol 20 日 vs inverse-vol 60 日。
- IS 2015–2021；OOS 2022–2026（只跑一次）。

### 結果
| 模式 | OOS CAGR | OOS Sharpe | OOS MDD |
|---|---:|---:|---:|
| 等權（baseline） | 16.22% | 1.972 | -6.60% |
| inverse-vol 20 | 17.84% | 2.057 | -6.41% |
| inverse-vol 60 | 18.08% | 2.085 | -6.36% |

成本（inverse-vol 60）：

| 成本 | OOS CAGR | OOS Sharpe | OOS MDD |
|---|---:|---:|---:|
| 5 bps | 17.54% | 2.029 | -6.50% |
| 10 bps | 16.64% | 1.936 | -6.72% |

Leave-one-out（inverse-vol 60, 2 bps）：

| 移除 | OOS Sharpe |
|---|---:|
| TX | 1.994 |
| TF | 1.903 |
| XIF | 2.048 |
| GTF | 2.021 |

### 紅隊檢查
- 成本 10 bps 後仍高於等權同成本
- 但未達 +0.15 Sharpe 門檻
- 拿掉 TF 後低於 baseline
- 尚未 PBO/DSR

### 判定
**NEEDS-MORE**

- 方向有效但幅度不足
- 依賴 TF
- 不進正式版本

### 建議
- 不調更多權重參數
- 下一輪测 B6 現貨 confirmation 或 C2 ATR 停損

## 2026-11-16 ｜ B6 現貨量能/法人流 confirmation

### 設定
- 現貨因子：as-of universe turnover z、breadth、sector net_value z
- 合成 score：0.4 turnover + 0.3 breadth + 0.3 flow
- confirmation 套在多市場 portfolio；只改 filter
- 成本 2 bps；IS 2015–2021；OOS 2022–2026

### 結果
| Filter | Threshold | OOS CAGR | OOS Sharpe | OOS MDD |
|---|---:|---:|---:|---:|
| none（baseline） | — | 16.22% | 1.972 | -6.60% |
| binary | 0.0 | 10.24% | 1.538 | -4.73% |
| half | 0.0 | 13.47% | 1.877 | -5.69% |
| binary | 0.2 | 8.89% | 1.635 | -4.85% |
| half | 0.2 | 12.75% | 1.999 | -4.24% |

Threshold 鄰近（half）：

| Threshold | OOS Sharpe | OOS MDD |
|---:|---:|---:|
| -0.2 | 2.107 | -5.50% |
| -0.1 | 1.912 | -5.70% |
| 0.0 | 1.877 | -5.69% |
| 0.1 | 1.933 | -5.30% |
| 0.2 | 1.999 | -4.24% |
| 0.3 | 2.009 | -4.30% |

### 紅隊檢查
- 有部分設定降 MDD，但報酬同步下降
- threshold 無單調平原：-0.2 最好、-0.1/0 差、0.2/0.3 回升
- 參數像單點/非穩定
- 現貨 flow 只用 33 龍頭/265 as-of，不是全市場
- 尚未成本敏感度/PBO

### 判定
**NO-GO**

- 沒有穩定增加報酬
- 只有部分 threshold 降 MDD
- 參數非單調，不能採信
- 不進正式版本

### 建議
- 不調更多 threshold
- 若要保留，只能作 risk overlay 觀察，不作 alpha
- 下一輪：C2 ATR 停損，或補獨立 reviewer/risk agent

## 2026-11-16 ｜ C2 ATR 停損

### 設定
- 多市場 ensemble；每市場 target15；組合10%；成本2 bps；roll-adjusted。
- 每個市場加 ATR20 × 2/3/4 固定停損。
- 觸發後冷卻 5 日。
- 只改停損 overlay。

### 結果
| ATR k | IS Sharpe | OOS CAGR | OOS Sharpe | OOS MDD |
|---:|---:|---:|---:|---:|
| 0（baseline） | 2.236 | 16.22% | 1.972 | -6.60% |
| 2 | 2.025 | 19.37% | 1.912 | -8.27% |
| 3 | 2.013 | 18.57% | 1.832 | -8.33% |
| 4 | 2.022 | 18.76% | 1.837 | -8.33% |

### 紅隊檢查
- 停損讓 OOS CAGR 上升，但 Sharpe 下降
- MDD 反而變大（-6.60% → -8.33%）
- 停損後冷卻造成 miss rebound
- 尚未做成本 5/10、PBO

### 判定
**NO-GO**

- 不符合「MDD 改善或 Sharpe +0.15」
- 停損在此策略是負向
- 不進正式版本

### 建議
- 不加 ATR 停損 overlay
- 不再調 ATR k 或冷卻期
- 下一輪改测 D1 Donchian exit 或補 Execution/Compliance

## 2026-11-16 ｜ D1 Donchian exit

### 設定
- 只改 DC 出場：20 → 10/30/40（預先註冊）；另測 5、15 作為鄰近探索。
- 進場 55、TSMOM、MA、成本、roll 凍結。
- OOS 2022–2026。

### 結果
| Exit | OOS CAGR | OOS Sharpe | OOS MDD |
|---:|---:|---:|---:|
| 5（探索值） | 17.70% | **2.241** | **-5.94%** |
| 10 | 17.10% | 2.115 | -6.14% |
| 15（探索值） | 16.60% | 2.037 | -6.20% |
| 20（baseline） | 16.22% | 1.972 | -6.60% |
| 30 | 15.78% | 1.890 | -6.85% |
| 40 | 15.00% | 1.765 | -7.67% |

### Exit 5 robustness
- 成本 5 bps：OOS Sharpe 2.181
- 成本 10 bps：OOS Sharpe 2.081（仍高於 baseline 1.972）
- Leave-one-out：TX 2.116、TF 2.058、XIF 2.123、GTF 2.252
- 全期 Sharpe 2.417、IS 2.541

### 紅隊檢查
- 預先註冊的 exit10 只 +0.143，未達 +0.15
- exit5 是事後加入，非預先註冊
- 出場越短越好呈單調，沒有平原
- 尚未 PBO/DSR、獨立 review
- 交易次數/滑價未細查

### 判定
**NEEDS-MORE**

- exit5 是強候選，但 selection bias 明顯
- 不進正式版本
- 需 PBO/DSR + 獨立 Red Team 才可考慮

### 建議
- 不再調 exit 參數
- 下一輪做 exit5 的 PBO/DSR 與獨立 review
- 或先固定 exit20 不改

## 2026-11-16 ｜ D1 exit5 PBO/DSR

### 設定
- 6 個 exit：5/10/15/20/30/40
- CSCV 16 blocks
- anchored walk-forward 四折
- 成本 2 bps；roll-adjusted

### Walk-forward
| Train | Test | 選中 | Test Sharpe | Test 報酬 |
|---|---|---|---:|---:|
| 2015–2018 | 2019–2020 | exit_5 | 3.126 | +61.0% |
| 2015–2020 | 2021–2022 | exit_5 | 1.734 | +31.5% |
| 2015–2022 | 2023–2024 | exit_5 | 2.645 | +40.1% |
| 2015–2024 | 2025–2026 | exit_5 | 2.596 | +41.5% |

OOS 合計：+319.5%、CAGR 20.8%、Sharpe **2.50**、MDD **-5.94%**。

### PBO / DSR
- PBO **0.0%**
- 平均 OOS rank 1.0 / 6
- DSR **≈1.0**
- 四折都選 exit5

### 紅隊檢查
- 預先註冊值只有 10/20/30/40；exit5 是事後探索
- 六個 exit 高度相關，PBO 可能偏樂觀
- 尚無獨立 Red Team
- 尚未 pre-registered replication
- 交易次數/滑價未細查

### 判定
**CONDITIONAL / NEEDS-MORE**

- 統計上非常強
- 但 selection bias 未完全排除
- 不進正式版本
- 需獨立 Red Team + 預先註冊 replication


## 2026-11-17 ｜ E1 Carry / Roll Yield

### 假設
近月/次月 term structure 的 roll yield 有 alpha，或對 trend 有增量。

### 設定
- TX/TF/XIF/GTF
- 近月/次月收盤價；roll yield 年化
- threshold 0/1/2/3%
- standalone、50/50 blend、trend carry filter
- IS 2015–2021；OOS 2022–2026
- 成本 2 bps；roll-adjusted return

### 結果
| 策略 | OOS CAGR | OOS Sharpe | OOS MDD |
|---|---:|---:|---:|
| trend baseline | 16.22% | 1.972 | -6.60% |
| carry 0.00 | -1.17% | -0.107 | -17.66% |
| carry 0.01 | 0.66% | 0.126 | -14.80% |
| carry 0.02 | -0.98% | -0.119 | -13.79% |
| carry 0.03 | -0.83% | -0.129 | -12.46% |
| blend 50/50 | 4.85% | 0.974 | -5.46% |
| carry filter | 10.77% | 1.757 | -5.60% |

### 判定
**NO-GO**

- Carry standalone 無 alpha
- Blend 嚴重稀釋
- Filter 只降 MDD，Sharpe 仍下降
- 不符合 success criteria

### 建議
- 不調 threshold
- 若重做，先改進 term structure / roll 計算
- 下一輪：CVaR / tail-risk sizing，或 Regime filter


## 2026-11-17 ｜ E2 CVaR / Tail-Risk Sizing

### 設定
- rolling 60/120 日 historical 95% CVaR
- target CVaR 1.0/1.5/2.0%
- 降杠杆 overlay，不改 alpha
- 成本 2 bps；IS 2015–2021；OOS 2022–2026

### 結果
| 策略 | OOS CAGR | OOS Sharpe | OOS MDD |
|---|---:|---:|---:|
| baseline | 16.22% | 1.972 | -6.60% |
| CVaR 120/1.0% | 15.42% | 1.978 | -5.57% |
| CVaR 60/1.0% | 14.60% | 1.896 | -6.02% |

### Robustness
- 成本 5 bps：1.923
- 成本 10 bps：1.830（baseline 10 bps 約 1.824）
- leave-one-out：TX 1.887、TF 1.807、XIF 1.905、GTF 1.990
- 不穩定

### 判定
**NO-GO**

- MDD 改善但 Sharpe 無實質提升
- 成本後優勢消失
- 依賴部分市場
- 不進正式版本

### 建議
- 不調 window/target
- 下一輪：Regime filter 或停止研究、等 Red Team

## 2026-11-18 ｜ S1 波動壓縮突破（G1）

### 假設
波動壓縮（20 日 std 落在 120 日低 20%）後的突破更有延續性。

### 設定
- squeeze：20 日 std < 120 日 20% 分位
- 進場：close[t-1] 突破 20 日高低（shift 1）
- 出場：反向 10 日突破
- TX 單市場 與 TX/TF/XIF/GTF 四市場
- 2 bps；roll-adjusted；無 lookahead

### 結果（OOS）
| 版本 | OOS CAGR | OOS Sharpe | OOS MDD |
|---|---:|---:|---:|
| trend TX | 6.61% | 0.693 | -17.51% |
| squeeze TX | 0.22% | 0.067 | -20.25% |
| trend 4 | 3.51% | 0.480 | -9.83% |
| squeeze 4 | -0.21% | -0.023 | -11.25% |

### 判定
**NO-GO**

- squeeze 大幅劣於 baseline
- 過度限制進場，錯過趨勢，OOS 近乎 0
- 不調 q/entry/exit 硬拗

### 備註（有用觀察）
- 單市場 TX trend OOS Sharpe 0.693，但 MDD -17.5%
- 四市場 trend OOS Sharpe 0.480，但 MDD -9.8%
- 分散降低 MDD，也降低 Sharpe；未來權衡需考慮

## 2026-11-18 ｜ S2 指數均值回歸（嚴格停損）

### 設定
- z = (close - SMA20)/std20，shift 1
- 進場 z≤-2 多、z≥+2 空；出場 z 回 0 或 2×ATR 停損
- TX 單市場，2 bps，roll-adjusted，無 lookahead

### 結果（OOS）
| 版本 | OOS CAGR | OOS Sharpe | OOS MDD |
|---|---:|---:|---:|
| trend TX | 6.61% | 0.693 | -17.51% |
| meanrev TX | 0.07% | 0.061 | -21.37% |

Full Sharpe -0.073、MDD -31.4%。

### 判定
**NO-GO**

- 均值回歸在指數期貨單邊趨勢中連續逆勢虧損
- 停損仍無法改善，MDD 更深
- 不調 entry/exit/stop 硬拗

## 2026-11-18 ｜ H1 / H1.1 VCP 選股（Stage2+RS）

### 設定
- Stage2（>150/200MA、200MA 向上）+ RS63 排名，每月 top20 等權 long-only
- 交易對應個股期貨（continuous adj_close，流動性 filter 日均量≥50）
- H1.1 加熊市 regime filter：TAIEX > 200MA 才持有（shift 1）
- 2 bps、無 lookahead

### 結果（OOS）
| 版本 | OOS CAGR | OOS Sharpe | OOS MDD |
|---|---:|---:|---:|
| H1 | 23.12% | 0.796 | -42.29% |
| H1.1 regime | 27.89% | 0.957 | -42.29% |
| TAIEX | 22.33% | 1.012 | -28.47% |

### 判定
- H1：NO-GO（MDD -42%）
- H1.1：NEEDS-MORE（Sharpe 0.957 好，但 MDD 仍 -42%，regime filter 未壓到 OOS MDD）

### 下一步（單一變數）
- 加 per-position 停損 5–8%（VCP 操作規則），試壓 MDD

## 2026-11-18 ｜ H2a / H2b VCP 完整篩選

### 設定
- H1.1（Stage2+RS+regime）+ Gemini VCP 收縮（60/20/10 區間遞減 + 10日<12%）+ 量能萎縮（10日均量<50日×0.8）
- H2b：H2a + per-position 停損 -7%（close-based）

### 結果（OOS）
| 版本 | OOS CAGR | OOS Sharpe | OOS MDD |
|---|---:|---:|---:|
| H1.1 | 27.89% | 0.957 | -42.29% |
| H2a | 14.83% | 0.732 | -18.18% |
| H2b（-7% stop） | 7.25% | 0.539 | -22.84% |
| TAIEX | 22.33% | 1.012 | -28.47% |

### 判定
- H2a：NEEDS-MORE（MDD 大降，但 Sharpe 0.732 仍低於 TAIEX）
- H2b：NO-GO（停損使 Sharpe/MDD 皆變差）

### 結論
- VCP 篩選有效降風險，但報酬同步下降
- 修正後，沒有任何策略在風險調整上勝過持有 TAIEX


## 2026-11-18 ｜ VCP 型態篩選研究

### 結果
- setups 4554（2015–2026）
- 後續 5/10/20 日 hit(>0) ≈ 0.48–0.51，mean ≈ 0.3%–1.1%，與全體無顯著差異
- 參數掃描無法提高交集

### 判定
**NO-GO**：日線 VCP 篩選在台灣 as-of universe 沒有可測的 edge。

### 建議
- 不再用日線參數掃描硬找
- 若要繼續，需換到日內、或加入 RS/回踩/停損的完整交易層級（且需獨立 holdout）


## 2026-11-18 ｜ VCP 可交易回測（現股 vs 個股期貨）

### 現股（成本敏感）
- 2 bps：OOS Sharpe 1.275；20 bps：1.151；50 bps：0.939（TAIEX OOS 1.101）
- 台灣現股真實成本 ~0.5% 下，VCP 不再勝 TAIEX

### 個股期貨（低交易成本）
| 成本 | Full Sharpe | Full MDD | OOS Sharpe | OOS MDD |
|---:|---:|---:|---:|---:|
| 2 bps | 0.648 | -47.93% | 1.293 | -24.59% |
| 10 bps | 0.589 | -49.38% | 1.249 | -25.43% |
| 20 bps | 0.515 | -51.14% | 1.193 | -26.46% |
| TAIEX | 0.983 | -28.55% | 1.012 | -28.47% |

### 判定
- OOS 2022–2026 勝 TAIEX，但 **Full MDD -48%～-51% 不可接受**
- Full Sharpe 0.52–0.65 遠低於 TAIEX 0.98 → edge 不穩定，多為 OOS regime 紅利
- **不進 live**

### 結論
- 修正 lookahead 與成本後，VCP（嚴格版）在個股期貨 OOS 有訊號，但全期風險過大、不穩定
- 尚未找到「全期穩健且風險可控」的策略


## 2026-11-18 ｜ VCP Trade-level R:R

### 設定
- 進場：嚴格 VCP 突破，下一日 open
- 停損：-5%（-1R）；保本 +1R；ATR×3 移動停盈；max_hold 60
- 成本：10 bps（期貨）／50 bps（現股）

### 結果（per-trade R）
| 停損 | 成本 | 交易數 | 勝率 | 平均 R | 平均贏 | 平均輸 | PF |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 5% | 10 bps | 350 | 40.0% | +0.745 | +3.23R | -0.91R | 2.36 |
| 5% | 50 bps | 350 | 35.7% | +0.581 | +3.43R | -1.00R | 1.90 |
| 7% | 10 bps | 350 | 45.1% | +0.551 | +2.28R | -0.87R | 2.16 |
| 7% | 50 bps | 350 | 42.3% | +0.435 | +2.30R | -0.93R | 1.81 |

### 判定
- 這是修正後**第一個正期望值**的結果：40% 勝率、PF 1.8–2.4
- 但 median_R 為負（右偏，靠少數大贏家）
- **仍需 IS/OOS 切分 + 年化報酬 + 0.3% 倉位模擬**，否則只是樣本內期望值


## 2026-11-18 ｜ VCP 出場方式研究

### 結果
| 出場 | 勝率 | 平均 R | PF |
|---|---:|---:|---:|
| ATR3 | 39.4% | +0.588 | 2.07 |
| ATR4 | 35.1% | +0.832 | 2.39 |
| ATR5 | 34.0% | +0.917 | 2.45 |
| ATR6 | 33.1% | +0.928 | 2.41 |
| MA10 | 40.9% | +0.334 | 1.53 |
| MA20 | 36.9% | +0.345 | 1.54 |

- 放寬 ATR（4→5）PF 上升；MA10/MA20 出場較差（PF 1.5）
- 被 ATR3 掃出後 10/20 日仍上漲 53%/56%（少賺 1~2%）

### 組合（0.5% 風險、RS top50%、最多 10 檔）
| ATR | CAGR | Sharpe | MDD |
|---:|---:|---:|---:|
| 4 | 7.35% | 0.82 | -9.86% |
| 5 | 7.30% | 0.82 | -10.65% |
| 6 | 6.91% | 0.78 | -10.96% |

### 最終配置
- 嚴格 VCP 突破 + RS top50% + -5% 停損 + 保本 +1R + ATR4 移動止盈 + 0.5% 風險 + 最多 10 檔
- 年化 ~7.3%、Sharpe ~0.82、MDD ~-9.9%


## 2026-11-18 ｜ 前視偏差拆解
- corr(訊號, 當日報酬)=+0.065、corr(訊號, 隔日報酬)≈0
- 原 bug 偷「當日收盤」漂移，複利放大成 Sharpe 2.08（正確版 0.75）
- oracle(未來1日) Sharpe 2.21，只比 bug 高 0.13 → 洩漏源是當日收盤，非未來


## 2026-11-19 ｜ G1 期現基差套利
- 基差統計：TX前月-TAIEX(價格) mean -13.3、std 83.4、正價差 32%
- 逐契約 carry：thr>20 毛 PF 87.6、勝率 82%、avg +73.1 點
- 成本敏感：0.2% 成本 PF 5.16；0.385% 成本 PF 0.96（打平）
- 判定 NO-GO：基差太薄（~0.32%）< ETF 來回成本（0.2~0.385%）
- 啟示：台灣「期現」套利被現貨成本殺死；應改測「期貨對期貨」低成本的配對套利


## 2026-11-19 ｜ G1 方法學修正（重要）
- 文件明示：期現套利「絕對不可用日 K 線」回測
  - 現貨收 13:30、期貨收 13:45 → 15 分鐘時間錯位，日線產生假性價差 = Phantom Alpha
  - 結算用 13:00–13:30 TWAP，非 13:30 收盤
  - 需 1 分鐘/tick 的同步 Bid/Ask 報價 + point-in-time 除權息/契約調整
- 因此我方先前 G1（日線）回測結果「毛 PF 87 / 成本後 NO-GO」本身建立在無效資料上
- 修正判定：G1「無法用現有資料評估」，需 1 分鐘/tick 資料重做
- G2 配對交易同樣需要盤中即時價差 Z-score + 雙邊同步下單（Legging Risk）


## 2026-11-19 ｜ 正價差常態分布（日線初步）
- 台指期：P50 -0.12%、P90 +0.25%、P95 +0.42%（>0.6% 僅 2.4%）
- 個股期貨（剔除除權息）：P50 0.00%、P75 +0.39%、P90 +0.72%、P95 +0.95%（>0.6% 僅 13.5%）
- 與文件參考區間高度吻合（個股套利區 +0.60~0.80%）
- 結論：常態每筆淨報酬 ≈ +0.34%~+0.58%（扣 0.38% 成本），非 1.5%
- 18% 需每筆 1.5%（尾端）或槓桿，日線下不可達


## 2026-11-19 ｜ 正價差尖峰均值回歸
- basis >0.6% 後：5日 median -0.69%、10日 -0.74%、15日 -0.78%（下降佔比 88~91%）
- 10 日內完全回歸 44%、腰斬 57%
- 短週期(10日)回歸年化淨 ~12.8% vs 持至結算 ~4.1%（ETF 0.385% 成本）
- 提醒：日線 phantom、肥尾(~10% 不回落)、參數需 OOS


## 2026-11-19 ｜ basis 回歸停損與風險控制
- 停損掃描（進場0.6%、持10日、成本0.4%）：
  無停損 PF 22.4/勝率91%/年化29%；停損越緊越糟（0.9%停損 PF 3.7/年化17%）
- 原因：basis 強均值回歸，停損把會贏的單洗掉；且 -11.6% 單日跳空擋不住停損
- 正確風控 = 部位控風險（單筆名目 ≤ 帳戶8%，12%跳空=1%虧損），不是 basis 停損
- 台積電應備資金：標準期貨需 ~6000萬（1口名目500萬=8%門檻）；小型期貨需 ~300萬
- 360萬：只能做小型台積電（名目25萬=6.9%，最大虧損0.8%）


## 2026-11-19 ｜ basis 回歸集中部位組合模擬（日線 phantom）
- K=2檔：X 20/25/30% → CAGR 19.7/25.1/30.8%、MDD -5.1/-6.4/-7.6%
- K=3檔：X 20/25/30% → CAGR 33.1/42.9/53.3%、Sharpe 1.63、MDD 同上
- 結構結論：部位 X% 放大→報酬/風險同步升；檔數 K 增加→Sharpe 提升（分散有助）
- 最佳結構：X 20~25% + K=3（Sharpe 1.63）
- 對照 8%/12%：X=8% 年化僅 ~2.3%，過保守；20~30% 才有效
- 絕對值 phantom，需 tick 校正


## 2026-11-19 ｜ basis 回歸 5 年概推（日線 phantom）
- 2021-11~2026-11：19,950 筆、勝率 79.1%、PF 4.19、最大單筆 -11.6%
- 集中組合(K=3,X=25%)：CAGR 43.1%、Sharpe 1.37、MDD -6.2%、Calmar 6.93、5.98x
- 誠實：此為 phantom 上限；tick 版粗估縮水 1/3~1/5 → CAGR 9~14%、Sharpe 0.5~0.7
- 可信：basis 均值回歸方向有效（勝率/PF），絕對報酬不可信


## 2026-11-19 ｜ Phase 1 同步 basis 驗證（重大）
- Shioaji 正式權限開通，1分K 可抓（2022 起約 4 年）
- 同步(13:20) vs 日線 basis（20 天，2330/2454）：
  - 同步 std 0.18~0.22%；日線 std 2.6~2.9% → phantom 放大 12~16 倍
  - 同步 basis 幾乎不超過 0.6% 成本門檻（2330 為 0 天）
  - 日線卻有假尖峰（2454 5 天 >0.6%）
- 結論：basis 回歸策略的「91%勝率/20~53%年化」是日線 phantom 堆出，
  同步報價下 edge 幾乎消失


## 2026-11-19 ｜ Phase 1 中小型高波動股 phantom 驗證
- 3017 奇鋐 2.1x、6669 緯穎 20.0x、5269 祥碩 5.5x、9958 世紀鋼日線std 6.1%
- 同步 basis std 仍小（0.2~0.5%），日線假尖峰更大
- 部分契約碼需修正（5274/6510 無重疊、9958 同步0%、3661 NaN）
- 結論：phantom 跨大中小型皆成立，同步 basis 太薄，basis 回歸 edge 為 phantom


## 2026-11-19 ｜ 同步 1分K 重測原策略
- 同步 basis 分布（13:20，2024~2026）：P50 0.170%、P90 0.549%、P95 0.708%、>0.6% 7.44%
- basis 回歸（同步）：年化 3.1%、Sharpe 2.20、MDD -1.4%（日線 phantom 20~53% → 真實 3.1%）
- 配對 z-score：富邦金-國泰金 56%（有 beta 前視 bug，不可信）；台泥-亞泥/中鋼-東鋼 幾乎無交易
- 結論：phantom 灌水 7~17 倍；basis 回歸真實報酬僅 3.1%；配對需修正 beta 前視


## 2026-11-19 ｜ 配對 beta 前視修正後重測
- 修正：60 日滾動 beta（shift 1），非全期 beta
- 結果：富邦金-國泰金 -89.6%/Sharpe -0.86、台泥-亞泥 -98.9%、中鋼-東鋼 -71.7%、鴻海-廣達 0.0%
- 之前「富邦金-國泰金 56%/Sharpe 2.51」是 beta 前視假象
- 結論：台灣個股期貨協整關係不穩定，配對交易賠錢，無均值回歸 edge


## 2026-11-19 ｜ 日內 Donchian 趨勢突破（TXF 5分K）
- 20/10、55/20、10/5 三組，0/1/2 tick 滑價
- 全部 Sharpe ≈ 0 或為負（毛績效就無 edge），MDD -30%~-60%
- 結論：台指期日內趨勢突破無 edge，滑價後更糟


## 2026-11-19 ｜ 日內順勢訊號（20MA+5MA 同向）前視修正
- 修正前（用當日收盤分類）：全天雙多-雙空 +0.588%、t=4.31（看似顯著）
- 修正後（用前一日均線 shift 1）：+0.106%、t=0.79（不顯著）
- 逐年 t：2024=0.14、2025=0.57、2026=0.66，皆不顯著
- 結論：t=4.31 是「用當日收盤預測當日報酬」的前視假象，修正後無 edge
- 再次印證：訊號分類必須用「可取得的過去資訊」而非當日收盤


## 2026-11-19 ｜ 籌碼先行訊號 1：正價差擴大 + OI 連增
- 245 檔個股期貨，2015~2026
- 訊號2日：fwd10 +1.00%（基準 +0.73%）、fwd20 +2.17%（基準 +1.52%）
- 訊號3日：fwd20 +2.47%
- 超額：20日 +0.65%，但命中率 ~50% 不變（肥尾，非方向）
- 弱正訊號；basis 有 15 分鐘 phantom，需 tick 驗證
