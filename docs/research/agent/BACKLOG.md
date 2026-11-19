> ⚠️ **本文件含 2026-11-18 以前的績效數字，已因全域 1 日 lookahead 失效。**
> 修正後結果見 [LOOKAHEAD_BUG.md](LOOKAHEAD_BUG.md) 與 [CORRECTED_EXPERIMENTS.md](CORRECTED_EXPERIMENTS.md)。

# Research Backlog

> 狀態：pending / in_progress / review / done / archived
> 優先序依 RESEARCH_OPERATING_SYSTEM 評分

| ID | 面向 | 假設 | 原始 → 替代 | 狀態 | 優先 |
|---|---|---|---|---|---|
| B1 | 進場 | MA 慢線不是單點最佳 | MA60 → 80/100/120 | archived (NO-GO) | 1 |
| B2 | 進場 | TSMOM lookback 有平原 | 63→42/84；126→105/147 | archived (NO-GO) | 1 |
| A1 | 標的 | 等權不是最佳風險配置 | 等權 → inverse-vol / risk parity | needs-more (inverse-vol 60) | 2 |
| C2 | 停損 | ATR 停損可降尾部 | 無 → ATR20×2/3/4 | archived (NO-GO) | 3 |
| D1 | 出場 | DC exit 20 不是最佳 | 20 → 10/30/40；exit5 candidate | conditional (PBO 0%, DSR≈1) | 4 |
| B3 | 進場 | DC 55 有平原 | 55 → 40/70 | pending | 5 |
| A2 | 標的 | 四市場子集有 selection bias | all4 → 去 GTF / 去 XIF | pending | 6 |
| C4 | 停損 | trailing 比固定停損好 | 無 → ATR×4/5 或 12% | pending | 7 |
| B6 | 進場/確認 | 股市量能/法人流對期貨有增量資訊 | 純期貨訊號 → 加入現貨量能/法人流 confirmation | archived (NO-GO) | 8 |
| E1 | 經濟來源 | Carry / roll yield 有增量 | 近月/次月 roll yield → standalone/blend/filter | archived (NO-GO) | 9 |
| E2 | 風控 | CVaR overlay 可降尾部且不傷 Sharpe | rolling CVaR → 降杠杆 | archived (NO-GO) | 10 |

| S1 | 進場 | 波動壓縮後突破更有延續性 | squeeze filter + 20/10 breakout | archived (NO-GO) | 11 |

| S2 | 進場 | 指數超買超賣回歸 | z-score 均值回歸 + 2×ATR stop | archived (NO-GO) | 12 |

| H1 | 選股 | Stage2+RS 選股優於大盤 | top20 等權 long-only | archived (NO-GO, MDD -42%) | 13 |
| H1.1 | 選股 | regime filter 壓 MDD | TAIEX>200MA 才持有 | needs-more (Sharpe 0.957, MDD -42%) | 14 |

| H2a | 選股 | VCP 收縮+量能降 MDD | H1.1 + VCP screen | needs-more (Sharpe 0.732, MDD -18%) | 15 |
| H2b | 風控 | per-position stop -7% 提升 Sharpe | H2a + -7% stop | archived (NO-GO) | 16 |

| VCP-resume | 研究 | 待小型期貨歷史更長/日內資料後，重驗 VCP 選股胖尾機制 | 機制有效但資料不足 | — | resume later |

| basis-dist | 研究 | 結算前 1 個月「正價差」分布（常態分佈水準） | 需歷史 tick/1分K 同步 Bid/Ask | — | waiting-data |
