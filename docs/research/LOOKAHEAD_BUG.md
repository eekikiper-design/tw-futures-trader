# 全域 1 日前視偏差（Lookahead Bug）修正

> 日期：2026-11-18 ｜ 版本：1.34.0 ｜ 嚴重度：CRITICAL

## 1. 問題

研究 pipeline 的趨勢訊號用「當日收盤 `close[t]`」決定當日部位 `pos[t]`，卻以當日報酬 `ret[t]=close[t]/close[t-1]-1` 結算：

```text
pos[t] 用到 close[t]
ret[t] = close[t]/close[t-1] - 1
raw = pos[t] * ret[t]
```

這是**用收盤才知道的訊號，去賺當日報酬** = 前視偏差。

影響範圍：

- `src/tw_futures/research/trend.py` 的 tsmom / ma / donchian
- `portfolio_returns` 及所有 scripts 內的 portfolio 結算
- baseline、B1/B2/A1/B6/C2/D1/E1/E2、2007–2014 壓力、1.4× 槓桿候選
- 每日 paper 訊號（`paper_daily.py` 經 `trend_ensemble` 委派）

## 2. 修正

訊號統一 lag 1 日（`.shift(1)`）：

- `donchian_positions` / `tsmom_positions` / `ma_positions` 輸出後 `.shift(1).fillna(0)`
- `trend_ensemble.py` 的 component 路徑移除重複 shift

## 3. 修正後 baseline

| 區間 | CAGR | Sharpe | MDD |
|---|---:|---:|---:|
| Full 2015–2026 | 6.10% | **0.776** | -11.56% |
| IS 2015–2021 | 7.92% | 0.972 | -11.56% |
| OOS 2022–2026 | 3.51% | **0.480** | -9.83% |

（修正前：Full Sharpe 2.129、OOS 1.972、MDD -6.60%）

## 4. 失效結果

以下先前結論**全部失效**，不得作為 paper/live 依據：

- baseline Sharpe 2.13 / OOS 1.97
- D1 exit5（CONDITIONAL）→ REJECT，exit5 修正後劣於 exit20
- A1 / B2 的 +0.11 改善
- 2007–2014 危機壓力 Sharpe 1.13 / 2008 +13.77%
- 1.4× 槓桿候選（建立於 lookahead 數字）

## 5. 下一步

1. 用修正後 pipeline 重跑全部實驗，建立可信基準
2. 補 run.json / 資料快照，避免 CSV 覆寫漂移
3. OOS 紀律：探索值不得進選參
4. 在此之前，不採納任何策略、不放大 paper、不談 live
