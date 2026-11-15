# Multi-lookback Trend Ensemble

> 日期：2026-11-15 ｜ 版本：0.65.0
> 標的：MTX 近月合約；benchmark：TAIEX 總報酬指數

## 1. 策略

四個訊號等權平均：

- Donchian 55/20
- TSMOM 63 日
- TSMOM 126 日
- MA 20/60

每天：

```text
signal = average(四個訊號)
scale = target_vol / 20 日已實現波動
position = signal × min(scale, 1.0)
```

- 多空皆可
- 每日 rebalance
- 訊號 shift 1 日
- 成本 2 bps / 次
- 無槓桿上限：position ∈ [-1, 1]

## 2. 全期（2015–2026）

| 版本 | 總報酬 | CAGR | Sharpe | MDD | 平均曝光 |
|---|---:|---:|---:|---:|---:|
| TAIEX TR | +615.2% | 18.7% | 1.03 | -28.6% | 100% |
| MTX B&H | +373.9% | 14.5% | 0.78 | -31.5% | 100% |
| Ensemble 15% | **+712.6%** | **20.0%** | **1.59** | **-10.2%** | 62% |
| Ensemble 12% | +514.0% | 17.1% | 1.58 | -8.3% | 55% |
| Ensemble 10% | +373.2% | 14.5% | 1.56 | -7.5% | 49% |

## 3. IS / OOS

IS：2015–2021；OOS：2022–2026

| 版本 | IS CAGR | IS Sharpe | OOS CAGR | OOS Sharpe | OOS MDD |
|---|---:|---:|---:|---:|---:|
| TAIEX TR | 14.8% | 0.99 | 24.6% | 1.10 | -28.5% |
| Ensemble 15% | 16.9% | 1.48 | **24.7%** | **1.73** | **-10.2%** |
| Ensemble 12% | 14.7% | 1.45 | 20.8% | 1.76 | -8.2% |
| Ensemble 10% | 12.7% | 1.43 | 17.2% | 1.74 | -6.9% |

## 4. 成本敏感度

| 成本 | Ensemble 12% OOS CAGR | OOS Sharpe |
|---|---:|---:|
| 2 bps | 20.8% | 1.76 |
| 5 bps | 20.3% | 1.73 |
| 10 bps | 19.6% | 1.67 |

成本提高到 10 bps 仍成立。

## 5. 判讀

- 單一趨勢策略不強，但多 lookback ensemble 明顯改善。
- 波動率目標把 MDD 壓到 -8%～-10%。
- OOS Sharpe 1.7 以上，且成本敏感度低。
- 以 TAIEX 市場 beta benchmark 來看，這是目前最好的結果。

## 6. 重要限制

- 只有單一市場（MTX）。
- 使用近月原始合約，roll gap 尚未用正式 roll 成本處理。
- 2 bps 已計，但未計保證金、滑價、部分成交。
- 尚未 walk-forward / PBO / Deflated Sharpe。
- 2026 只到 11/13。
- 不能直接 live。

## 7. 下一步

1. Walk-forward 參數穩定度
2. PBO / Deflated Sharpe
3. 正式 roll 成本
4. MTX 實際 tick / 滑價
5. 加入第二市場或股票期貨衛星
6. Paper trading

## 8. 結論

**Multi-lookback ensemble 是目前最有希望的版本。**

但它需要：

- 獨立 OOS 驗證
- PBO
- 正式成本
- Paper

才能進入下一階段。
