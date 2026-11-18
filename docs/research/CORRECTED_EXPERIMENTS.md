# 修正 Lookahead 後的重跑結果

> 日期：2026-11-18 ｜ 版本：1.37.0
> 基準：baseline OOS Sharpe 0.480、MDD -9.83%（2 bps）

## 1. 逐實驗 OOS（修正後）

| 實驗 | 變數 | OOS Sharpe | OOS MDD | 判定 |
|---|---|---:|---:|---|
| baseline | — | 0.480 | -9.83% | 基準 |
| B1 MA | 60→80 | 0.541 | -9.63% | NO-GO（無平原） |
| B1 MA | 100 / 120 | 0.509 / 0.515 | -10.69% / -10.03% | NO-GO |
| B2 TSMOM63 | 42 / 84 | 0.375 / 0.520 | -10.54% / -8.77% | NO-GO |
| B2 TSMOM126 | 105 / 147 | 0.382 / 0.382 | -9.67% / -9.37% | NO-GO |
| A1 inverse-vol | 20 / 60 | 0.479 / 0.512 | -8.86% / -8.92% | NO-GO |
| A1 inv60 cost10 | 60 | 0.360 | -9.71% | NO-GO |
| B6 spot flow | binary 0.2 | 0.832 | -5.87% | **NEEDS-MORE** |
| C2 ATR | 2 / 3 / 4 | 0.657 / 0.485 / 0.489 | -12.70% / -15.16% / -14.07% | NO-GO（MDD 惡化） |
| D1 exit | 10 | 0.506 | -9.23% | NO-GO（+0.026） |
| E1 carry filter | — | 0.425 | -7.96% | NO-GO |
| E2 CVaR | 120/1% | 0.553 | -7.76% | **NEEDS-MORE** |

## 2. 重點

- 修正前 OOS 1.97 → 修正後 0.48，全部實驗同步下修。
- 沒有任何實驗有「大而穩健」的改善。
- B6 binary 0.2 與 E2 cvar120/1% 看起來較好，但：
  - B6 threshold 0.2 是事後值、binary 大幅降低 exposure
  - E2 需補成本敏感與 LOO
- C2 停損讓 Sharpe 略升，但 MDD 惡化到 -12.7% 甚至 -15.2%，違反 10% 上限。

## 3. 結論

> 修正 lookahead 後，trend ensemble 的 edge 很弱（OOS Sharpe ≈0.48）。
> 目前不建議採納任何變體或槓桿；需先誠實面對「趨勢訊號可能沒有足夠 alpha」。

## 4. 下一步

1. B6 binary filter 補 exposure/trades/threshold robustness（可作 risk overlay 研究）
2. E2 cvar120/1% 補成本 5/10、LOO
3. 或換研究面向（carry/term structure 已 no-go，需重新找 factor）
