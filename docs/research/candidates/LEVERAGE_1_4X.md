# 候選版本：槓桿 1.4×（已失效）

> 日期：2026-11-18 ｜ 狀態：INVALIDATED（lookahead 修正，數字不可信）

## 1. 參數

```yaml
name: trend_ensemble_leverage_1_4x
target_portfolio_vol: 0.14
max_leverage: 1.4
markets: [TX, TF, XIF, GTF]
cost_bps: 2
max_mdd: 0.10
```

## 2. 績效

| 區間 | CAGR | Sharpe | MDD |
|---|---:|---:|---:|
| Full | 25.29% | 2.129 | -9.14% |
| OOS 2022–2026 | 23.22% | 1.972 | -9.14% |

成本敏感（OOS MDD）：2 bps -9.1%、5 bps -9.3%、10 bps -9.6%。

## 3. 狀態

- CANDIDATE，尚未成為正式版本
- 未改 `config/config.yaml` / `portfolio.yaml` / `risk_limits.yaml`
- 若要採納，需：
  1. 通過 `make validate`
  2. Red Team 審查
  3. 調整 `max_gross_exposure` 與 MDD 上限
  4. 人類批准

## 4. 風險

- MDD -9.14%（2 bps），接近 10% 上限
- 10 bps 下 -9.6%，緩衝不大
- 不建議在未經 paper 驗證前直接採用
