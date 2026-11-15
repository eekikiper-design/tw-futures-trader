# Ensemble Walk-Forward / PBO / DSR

> 日期：2026-11-15 ｜ 版本：0.66.0
> 凍結四個訊號；唯一參數：波動目標 8/10/12/15/18%

## 1. Walk-forward

Anchored train，每次用 train Sharpe 選波動目標，測下一個 2 年：

| Train | Test | 選中 | Train Sharpe | Test Sharpe | Test Return |
|---|---|---|---:|---:|---:|
| 2015–2018 | 2019–2020 | vol_15 | 1.41 | 1.81 | +48.8% |
| 2015–2020 | 2021–2022 | vol_15 | 1.55 | 1.05 | +27.2% |
| 2015–2022 | 2023–2024 | vol_15 | 1.41 | 1.63 | +42.1% |
| 2015–2024 | 2025–2026 | vol_15 | 1.45 | 2.17 | +75.8% |

四折都選 `vol_15`，參數穩定。

OOS 合計：

| 指標 | 數值 |
|---|---:|
| 總報酬 | +372.7% |
| CAGR | 22.8% |
| Sharpe | **1.67** |
| MDD | **-10.2%** |

## 2. PBO / CSCV

- 16 blocks、C(16,8) splits
- 5 個波動目標 config
- **PBO = 29.9%**
- 平均 OOS rank = 2.1 / 5

判讀：

- PBO 略低於常見 0.3 門檻，屬**邊緣通過**
- 不是非常穩健，不能視為完美
- 參數空間只有波動目標，沒有涵蓋「訊號成員選擇」的 selection bias

## 3. Deflated Sharpe

| 項目 | 數值 |
|---|---:|
| 最佳 config | vol_15 |
| 全期 Sharpe | 1.59 |
| 期望最大 Sharpe（N=5） | 0.43 |
| DSR | **0.99997** |

DSR 很高，但注意：

- 只修正 5 個波動目標 trials
- 沒有修正「先看 baseline 再選四個訊號」的 selection
- 真實 Deflated Sharpe 會比 0.99997 低

## 4. 結論

這是目前最完整的驗證：

- Walk-forward 參數穩定
- OOS Sharpe 1.67、MDD -10.2%
- PBO 29.9%，邊緣通過
- DSR 高，但 trial 数有限

**仍不能直接 live。**

缺口：

1. 單一市場 MTX
2. 近月原始合約 roll gap 未正式計成本
3. 無保證金/滑價/部分成交
4. 訊號成員 selection bias 未計入 PBO
5. 2026 只到 11/13

## 5. 下一步

1. 用 TAIFEX 官方 MTX 合約與 roll 成本重跑
2. 测第二市場（TX / 股票期貨流動性池）
3. 测成員選擇 PBO
4. Paper trading
5. 若 roll + 滑價後仍成立，才考慮 live
