# 新研究假設：日線 × 多標的

> 日期：2026-11-13 ｜ 版本：0.29.0
> 狀態：**preliminary，尚不可上線**

## 1. 為什麼換假設

5 分 K 單標的的策略全部扣成本後為負；主要問題是：

- 交易頻率太高
- 成本占比太高
- 單一標的、單一策略家族
- 沒有真正的 cross-sectional 預測優勢

新假設：

> 把週期拉到日線，並在多檔股票期貨之間做 cross-sectional momentum / reversion；用 MTX 做市場濾網。

## 2. 資料與方法

- 標的：`2303, 2308, 2317, 2330, 2454`（5 檔股票期貨）
- 市場濾網：MTX
- 期間：2023-01-03 ~ 2026-11-12
- 頻率：日線（由 1 分 K 的 08:45–13:45 交易日內資料聚合）
- 訊號：日收盤計算，套用到下一個交易日報酬
- 成本：turnover × bps（0 / 5 / 10 / 20 bps）
- 先不處理契約乘數、保證金、rollover；先看毛報酬是否有 edge

策略：

| 策略 | 規則 |
|---|---|
| `xs_momentum_60d_top2` | 60 日報酬前 2 名，等權；MTX > SMA100 才做多 |
| `xs_long_short_60d_top2` | 60 日報酬前 2 名做多、後 2 名做空；gross=1 |
| `xs_reversion_5d_top2` | 5 日報酬最弱 2 名，且站上 SMA200；每週 rebalance |
| `ts_momentum_50d` | 每檔 close>SMA200 且 50 日報酬>0；月度 rebalance |
| `buy_hold_equal_weight` | 5 檔等權買進持有 |
| `mtx_trend_100d` | MTX > SMA100 時持有 MTX |

## 3. 結果（成本 5 bps）

| 策略 | CAGR | Vol | Sharpe | Max DD | 曝光 | 年週轉 |
|---|---:|---:|---:|---:|---:|---:|
| `xs_momentum_60d_top2` | 60.9% | 37.1% | 1.47 | -35.0% | 62% | 5.8 |
| `xs_long_short_60d_top2` | 11.3% | 15.4% | 0.76 | -18.9% | 77% | 6.3 |
| `xs_reversion_5d_top2` | 28.7% | 31.6% | 0.96 | -42.6% | 43% | 32.3 |
| `ts_momentum_50d` | 47.9% | 30.9% | 1.42 | -40.3% | 70% | 5.3 |
| `buy_hold_equal_weight` | 52.8% | 33.0% | 1.45 | -31.4% | 100% | 0.0 |
| `mtx_trend_100d` | 20.1% | 20.2% | 1.01 | -28.8% | 74% | 9.2 |

### 子期間

| 策略 | 2023–2024 | 2025–2026 |
|---|---:|---:|
| `xs_momentum_60d_top2` | 17.8% | 40.5% |
| `xs_long_short_60d_top2`（5 日 rebalance） | **0.9%** | **14.7%** |
| `buy_hold_equal_weight` | 39.7% | 69.1% |

## 4. 重要發現

### 4.1 長線 momentum 是 beta，不是 alpha

`xs_momentum` 絕對報酬高，但：

- 子期間都**輸給 buy-and-hold**
- 曝光只有 62%，buy-and-hold 是 100%
- Sharpe 1.47 vs buy-and-hold 1.45，幾乎沒有風險調整優勢

這比較像是「在多頭市場選到強勢大型股」，不是可持續的 alpha。

### 4.2 Long-short 才是真正的 cross-sectional 測試

`xs_long_short_60d_top2`：

- 全期 CAGR 11.3%、Sharpe 0.76、Max DD -18.9%
- 2023–2024 只有 0.9%
- 2025–2026 14.7%
- 參數網格：CAGR 5.9%–18.4%，top1 較強、top2 較弱
- 300 次隨機 long-short 對照：
  - 實際 CAGR 11.27%，**94th percentile**
  - 隨機 p95 = 11.69%
  - 實際 Sharpe 0.76，p95 = 0.82

**結論：有訊號的味道，但沒有達到統計顯著（未超過 p95），而且子期間極不穩定。**

## 5. 限制

這還不能稱為可交易策略，因為：

1. 只有 5 檔大型股，存在 survivorship / universe 選擇偏誤
2. 2023–2026 是大多頭，沒有完整空頭 regime
3. 以日收盤訊號 + 下一日收盤報酬估算，尚未用 next-open 執行
4. 固定權重隱含每日 rebalance，實際期貨部位會漂移
5. 未計契約乘數、保證金、rollover、放空限制/流動性
6. 參數網格 6 組，已有 multiple testing；p94 不是 p95
7. Long-short 需要穩定的放空執行，股票期貨流動性可能不足

## 6. 判斷

**目前仍然沒有可上線策略。**

但這次的結果比 5 分 K 好：

- 至少 long-short 不是單純 beta
- 成本 20 bps 仍勉強為正
- 有明確的下一步可驗證

## 7. 下一步（依序）

1. **擴大 universe**：不要只挑 5 檔，改用流動性篩選的全部股票期貨
2. **next-open 執行**：用次日開盤而不是同日收盤
3. **OOS / walk-forward**：至少切 2023–2024 / 2025–2026，再看更長資料
4. **sector / beta neutral**：避免 long-short 仍偷帶 beta
5. **契約層回測**：乘數、保證金、rollover、放空成本
6. 只有通過以上，才進 paper。

## 8. 重現

```bash
python scripts/daily_research.py
python scripts/daily_robustness.py --random-runs 300
```

原始輸出：

- `reports/daily_research/.../summary.md`
- `reports/daily_robustness/robustness.json`
