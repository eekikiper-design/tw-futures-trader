# Fixed-margin sizing 回測比較

> 日期：2026-11-13 ｜ 版本：0.28.0
> 策略：7 個現有策略 ｜ 標的：2330 QFFR1 ｜ 週期：5 分 K
> 期間：2024-01-02 ~ 2026-11-12 ｜ 初始權益：1,000,000

## 1. 模式

`risk`（預設）：

```text
qty = min(
  equity × risk_per_trade_pct ÷ (stop_distance × multiplier),
  equity × max_margin_usage_pct - margin_used ÷ 每口保證金,
  max_position_contracts
)
```

`fixed_margin`：

```text
qty = min(
  equity × fixed_margin_pct ÷ 每口保證金,
  equity × max_margin_usage_pct - margin_used ÷ 每口保證金,
  max_position_contracts
)
```

fixed_margin **不套用 risk budget**，只受固定保證金比例、保證金上限、口數上限限制。

## 2. 實驗設定

- `max_position_contracts=20`（為了讓 sizing 差異有空間；專案預設仍為 3）
- `max_margin_usage_pct=0.5`
- fixed 比例：10% / 20% / 30%
- 每口保證金：`price × multiplier × margin_rate`
- 所有策略使用預設參數，沒有調參

## 3. 結果

| 策略 | Sizing | 總報酬 | 最大回撤 | Sharpe | 交易數 | 勝率 | PF | 成本 |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| ma_cross | risk | -93.81% | -93.81% | -7.76 | 431 | 19.03% | 0.16 | 240,202 |
| ma_cross | fixed_10% | -68.22% | -68.45% | -6.77 | 643 | 23.48% | 0.26 | 175,587 |
| ma_cross | fixed_20% | -87.93% | -87.93% | -6.88 | 501 | 21.36% | 0.20 | 220,102 |
| ma_cross | fixed_30% | -93.80% | -93.80% | -6.57 | 436 | 20.87% | 0.17 | 231,176 |
| mean_reversion | risk | -96.04% | -96.04% | -7.34 | 491 | 20.37% | 0.07 | 258,008 |
| mean_reversion | fixed_10% | -74.76% | -75.28% | -6.44 | 817 | 27.66% | 0.22 | 223,186 |
| mean_reversion | fixed_20% | -91.12% | -91.12% | -6.43 | 648 | 25.15% | 0.16 | 263,142 |
| mean_reversion | fixed_30% | -95.46% | -95.46% | -6.58 | 530 | 22.64% | 0.11 | 254,843 |
| market_profile_80 | risk | -8.77% | -8.77% | -2.00 | 19 | 5.26% | 0.05 | 8,744 |
| market_profile_80 | fixed_10% | -8.87% | -8.87% | -1.81 | 19 | 5.26% | 0.02 | 7,009 |
| market_profile_80 | fixed_20% | -18.02% | -18.02% | -1.91 | 19 | 5.26% | 0.03 | 14,729 |
| market_profile_80 | fixed_30% | -23.08% | -23.08% | -2.04 | 19 | 5.26% | 0.03 | 20,484 |
| pbd_inspired | risk | -21.31% | -22.80% | -2.09 | 71 | 36.62% | 0.35 | 55,297 |
| pbd_inspired | fixed_10% | -12.91% | -13.10% | -1.92 | 71 | 36.62% | 0.35 | 29,452 |
| pbd_inspired | fixed_20% | -25.64% | -26.03% | -1.89 | 71 | 36.62% | 0.36 | 58,242 |
| pbd_inspired | fixed_30% | -33.29% | -34.22% | -1.84 | 71 | 36.62% | 0.38 | 80,166 |
| opening_range_breakout | risk | -14.59% | -19.11% | -1.47 | 349 | 38.11% | 0.66 | 59,676 |
| opening_range_breakout | fixed_10% | -33.26% | -37.48% | -2.09 | 349 | 38.11% | 0.58 | 133,028 |
| opening_range_breakout | fixed_20% | -56.71% | -61.45% | -2.15 | 350 | 38.29% | 0.57 | 229,802 |
| opening_range_breakout | fixed_30% | -72.53% | -77.15% | -2.21 | 351 | 38.46% | 0.54 | 270,286 |
| range_reversal | risk | -1.62% | -2.60% | -0.96 | 20 | 35.00% | 0.39 | 5,121 |
| range_reversal | fixed_10% | -3.47% | -4.59% | -1.08 | 20 | 35.00% | 0.33 | 9,958 |
| range_reversal | fixed_20% | -6.92% | -9.47% | -1.07 | 20 | 35.00% | 0.34 | 20,687 |
| range_reversal | fixed_30% | -11.15% | -14.90% | -1.10 | 20 | 35.00% | 0.29 | 27,170 |
| rsi_kd_macd | risk | -80.60% | -80.83% | -5.02 | 324 | 29.94% | 0.15 | 184,637 |
| rsi_kd_macd | fixed_10% | -47.09% | -47.54% | -4.17 | 339 | 30.09% | 0.25 | 117,938 |
| rsi_kd_macd | fixed_20% | -71.14% | -71.81% | -4.19 | 330 | 30.30% | 0.23 | 175,538 |
| rsi_kd_macd | fixed_30% | -82.40% | -82.85% | -4.36 | 320 | 31.25% | 0.22 | 203,229 |

## 4. 判讀

- **沒有任何一個 sizing 模式讓策略轉正。**
- fixed 10% 在 `ma_cross`、`mean_reversion`、`pbd_inspired`、`rsi_kd_macd` 減少虧損，主要因為口數較小、破產速度較慢；不是策略 edge。
- fixed 10% 在 `opening_range_breakout`、`range_reversal` 反而更差；`market_profile_80` 幾乎不變。
- fixed 20% / 30% 幾乎都更差，因為成本與回撤放大。
- fixed_margin 不套用 risk budget，若停損很寬，單筆風險可能超過 risk 模式；**不建議直接上 live**。
- 這份比較含路徑依賴：sizing 改變權益、daily-loss halt 時點，交易數也會跟著變，不是純粹「同一批交易換口數」。

## 5. 結論

**fixed-margin sizing 是風險/資金管理工具，不是策略救星。**

目前專案應維持 `sizing_mode: risk` 為預設；若未來策略真的出現正期望，再考慮 fixed 10% 作為保守上限，並搭配：

- `max_margin_usage_pct` 降到 30% 或更低
- `account_min_available_margin` 保留緩衝
- `risk_indicator` 門檻（需真實期貨戶驗證）
- 先 paper/simulation，不急著 live

## 6. 重現

```bash
python scripts/sizing_compare.py \
  --start 2024-01-02 --end 2026-11-12 \
  --fixed-pcts 0.10,0.20,0.30
```

原始資料：`reports/sizing_compare/2024-01-02_2026-11-12_2330/comparison.csv`
