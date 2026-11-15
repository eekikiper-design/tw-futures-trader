# Ensemble 正式 Roll 成本驗證

> 日期：2026-11-15 ｜ 版本：0.67.0
> MTX 近月 roll-adjusted，roll 成本 0/1/2/5 bp

## 1. Roll 處理

- 使用 MTX 近月合約與 143 次 roll 日期
- roll 日移除新舊契約價格跳空
- 每次 roll 扣 `cost_bps`
- roll-adjusted OHLC 重跑 ensemble

```bash
python scripts/mtx_roll_adjust.py --cost-bps 2
python scripts/trend_ensemble.py --price-file data/market/MTX_rolladj_2bp.csv
```

## 2. Roll 成本敏感度

| Roll 成本 | Ensemble 15% CAGR | Sharpe | MDD |
|---|---:|---:|---:|
| 0 bp | 19.90% | 1.58 | -9.7% |
| 1 bp | 19.74% | 1.57 | -9.7% |
| 2 bp | 19.74% | 1.57 | -9.0% |
| 5 bp | 19.47% | 1.55 | -9.2% |

Roll 成本 0–5 bp 都成立。

## 3. Walk-forward / PBO（2 bp）

| Train | Test | 選中 | Test Sharpe | Test 報酬 |
|---|---|---|---:|---:|
| 2015–2018 | 2019–2020 | vol_15 | 2.42 | +71.9% |
| 2015–2020 | 2021–2022 | vol_15 | 0.91 | +22.6% |
| 2015–2022 | 2023–2024 | vol_15 | 1.63 | +38.4% |
| 2015–2024 | 2025–2026 | vol_15 | 1.75 | +57.9% |

OOS 合計：

| 指標 | 數值 |
|---|---:|
| 總報酬 | +360.6% |
| CAGR | 22.3% |
| Sharpe | **1.66** |
| MDD | **-9.0%** |

PBO：

- **18.8%**
- 平均 OOS rank：1.69 / 5
- 四折都選 `vol_15`

DSR：0.9998

## 4. 判讀

- 加入正式 roll 成本後，結果仍成立。
- PBO 從 29.9% 降到 18.8%，比之前更乾淨。
- 參數穩定：每次 walk-forward 都選 vol_15。
- 但這仍只涵蓋「波動目標」的 trial，不包含訊號成員選擇。

## 5. 限制

- 單一市場 MTX
- Roll 日價格跳空以近似方式移除
- 未計保證金、滑價、部分成交
- 未計訊號成員 selection bias
- 2026 只到 11/13

## 6. 結論

**這是目前最完整的版本：roll-adjusted + walk-forward + PBO。**

- Roll 成本 0–5 bp 都成立
- OOS Sharpe 1.66
- MDD -9.0%
- PBO 18.8%

仍不能 live；下一步是第二市場、實際滑價、paper。
