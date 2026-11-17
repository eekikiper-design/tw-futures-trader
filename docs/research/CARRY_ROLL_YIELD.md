# Carry / Roll Yield 研究

> 日期：2026-11-17 ｜ 版本：1.01.0

## 1. 假設

期貨近月/次月價差（term structure）提供 carry / roll yield：

- 近月 > 次月（backwardation）→ 做多期貨有正 roll yield
- 近月 < 次月（contango）→ 做空期貨有正 roll yield

問題：carry 是否能單獨產生 alpha，或對現有 trend ensemble 有增量？

## 2. 資料

- TAIFEX raw → `{TX,TF,XIF,GTF}_term.csv`
- 每日各到期月份收盤價
- 近月 = 最近到期；次月 = 下一個到期
- roll yield：

```text
(near - next) / near × 365 / days_between
```

- 訊號 shift 1 日
- 使用 roll-adjusted continuous return
- 成本 2 bps

## 3. 結果（OOS 2022–2026）

| 策略 | OOS CAGR | OOS Sharpe | OOS MDD |
|---|---:|---:|---:|
| trend baseline | 16.22% | 1.972 | -6.60% |
| carry threshold 0.00 | -1.17% | -0.107 | -17.66% |
| carry threshold 0.01 | 0.66% | 0.126 | -14.80% |
| carry threshold 0.02 | -0.98% | -0.119 | -13.79% |
| carry threshold 0.03 | -0.83% | -0.129 | -12.46% |
| trend + carry 50/50 | 4.85% | 0.974 | -5.46% |
| trend + carry filter | 10.77% | 1.757 | -5.60% |

## 4. 判定

**NO-GO**

- Carry standalone OOS Sharpe 接近 0 或負
- 50/50 blend 大幅降低報酬與 Sharpe
- Carry filter 只降 MDD，但 Sharpe 從 1.972 → 1.757
- 不符合「Sharpe +0.15」或「MDD 改善且 Sharpe 不降 >0.05」門檻

## 5. 限制

- 只用近月/次月，未测整條 curve
- 未處理近月流動性/換月成本細節
- 未测 carry 與 trend 的 regime 分段
- 樣本只有 2015–2026
- 尚未獨立 Red Team

## 6. 結論

> Carry 在這個實作下沒有增量，不進正式版本。
> 若未來要再测，應先改進 term structure / roll 計算，不要只調 threshold。
