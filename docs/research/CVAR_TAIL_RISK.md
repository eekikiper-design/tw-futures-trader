# CVaR / Tail-Risk Sizing 研究

> 日期：2026-11-17 ｜ 版本：1.02.0

## 1. 假設

用 rolling historical CVaR 估尾部風險；當 CVaR 升高時降低杠杆，可改善 MDD 而不傷害 Sharpe。

## 2. 方法

```text
CVaR_t = -mean(worst 5% of rolling 60/120 daily returns)
scale  = min(1, target_cvar / CVaR_t)
position = base_position × scale
```

- base：multi-market trend ensemble，10% target vol
- 訊號 shift 1 日
- 成本 2 bps
- 無新資料

## 3. 結果

最佳候選：window 120、target 1.0%

| 策略 | OOS CAGR | OOS Sharpe | OOS MDD | OOS CVaR |
|---|---:|---:|---:|---:|
| baseline | 16.22% | 1.972 | -6.60% | 1.03% |
| CVaR 120/1.0% | 15.42% | 1.978 | **-5.57%** | 0.97% |

符合「MDD 改善 ≥1pp、Sharpe 不降 >0.05」的表面條件。

## 4. Robustness

### 成本

| 成本 | OOS Sharpe | OOS MDD |
|---|---:|---:|
| 2 bps | 1.978 | -5.57% |
| 5 bps | 1.923 | -5.68% |
| 10 bps | 1.830 | -5.87% |

Baseline 10 bps 約 1.824；CVaR 幾乎沒有優勢。

### Leave-one-market-out

| 移除 | OOS Sharpe | OOS MDD |
|---|---:|---:|
| TX | 1.887 | -5.42% |
| TF | 1.807 | -6.01% |
| XIF | 1.905 | -5.51% |
| GTF | 1.990 | -5.29% |

拿掉 TX/TF/XIF 都低於 baseline 1.972。

### 參數鄰近

window 100–130、target 1.0–1.1% 有類似結果，但優勢很小且不穩定。

## 5. 判定

**NO-GO**

- MDD 改善存在，但 Sharpe 沒有實質提升
- 成本 10 bps 後優勢消失
- 依賴 GTF / 部分市場
- 不足以進正式版本

## 6. 限制

- historical CVaR 對 regime 切換反應慢
- 未测 EVT / Cornish-Fisher
- 未测 CVaR 與 vol target 的互動
- 尚未獨立 Red Team

## 7. 結論

> CVaR overlay 在這個實作下只換到小幅 MDD，沒有穩定 Sharpe 改善。
> 不進正式版本；不再調 window/target。
