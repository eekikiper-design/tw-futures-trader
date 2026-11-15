# Blended Sector Rotation 回測（20 日 prototype）

> 日期：2026-11-14 ｜ 版本：0.34.0
> 狀態：**流程驗證，不是策略結論**

## 1. 目的

在補滿 20 個交易日的 T86 法人資料後，跑一次：

```text
price_volume + institutional → blended sector heat
→ confirmed inflow
→ 龍頭股
→ 每日 rebalance
```

## 2. 資料與設定

- T86 / 類股指數：2026-10-15 ~ 2026-11-13（20 個交易日）
- 股價日線：2023-01-03 ~ 2026-11-13（既有 bars）
- `flow_mode=blended`
- `institutional_lookback=20`
- `confirm_days=3`
- 市場 regime：MTX > SMA100 才做多
- 最多 3 檔、每個板塊最多 1 檔
- 成本：5 bps × turnover
- 回測 window：2026-10-15 ~ 2026-11-13（19 個報酬日）

## 3. 結果

| 指標 | 策略 | 基準（全 universe 等權） |
|---|---:|---:|
| 總報酬 | **-1.62%** | -8.14% |
| Sharpe | -1.49 | -3.67 |
| 最大回撤 | -4.37% | -11.83% |
| 曝光 | 47% | 100% |
| 週轉 | 8.0 | 0 |

策略相對基準好，但這是 **19 天**、單一 window，不能推論 alpha。

## 4. 交易

前 9 個交易日有持倉，之後多為 risk_off / 無 confirmed inflow：

```text
2026-10-15  1301,4904,1101
2026-10-16  1301,4904,2603
2026-10-19  1301,4904,2002
2026-10-20  1301,4904,2002
2026-10-21  4904,1303,2002
2026-10-22  4904,2002,1303
2026-10-27  3045,1303,1101
2026-10-28  3045,2002,2882
2026-10-29  3045,2891,1101
```

## 5. 2026-11-13 決策包

`daily_intel --flow-mode blended`：

```text
market_regime: risk_off
電信    inflow  confirmed=True
金融    inflow  confirmed=True
航運    neutral
半導體  outflow
電子    outflow
candidates: none
```

板塊 inflow 但大盤 risk_off，所以不進場。

## 6. 為什麼不能說有 alpha

1. 只有 19 個報酬日
2. 只有 20 天法人資料
3. 沒有 OOS / walk-forward
4. 每日收盤訊號、下一日收盤報酬，未用 next-open
5. 等權、未計契約乘數/保證金/rollover
6. T86 是股數，`net_value` 用本地收盤價近似
7. universe 仍是偏大型股
8. 20 天內有 risk_on / risk_off 切換，樣本太短

## 7. 結論

**流程已打通，但策略結論無效。**

目前只能說：

- blended flow 可以產生 sector 排序
- decision packet / backtest 可以跑
- 需要更長 T86 歷史才能做真正回測

## 8. 完整 2023–2026（FinMind）

用 FinMind 33 檔 × 932 天法人資料，重跑 2023-01-03～2026-11-13（931 個報酬日）：

| 指標 | 策略 | 基準 |
|---|---:|---:|
| 總報酬 | +99.7% | +135.8% |
| CAGR | 20.6% | 26.1% |
| Sharpe | 0.78 | 1.50 |
| 最大回撤 | -32.6% | -21.8% |
| 曝光 | 67% | 100% |
| 週轉 | 350.7 | 0 |

**策略明顯輸給 buy-and-hold，風險調整後也較差。**

## 9. 1 年 partial 嘗試

2026-11-14 嘗試抓 2025-11-14～2026-11-13，但 TWSE WAF 在 124/261 日後阻擋，資料有缺口。

用目前 124 天法人資料跑 239 個交易日的 partial backtest：

| 指標 | 策略 | 基準 |
|---|---:|---:|
| 總報酬 | +43.5% | +52.8% |
| Sharpe | 1.19 | 2.31 |
| 最大回撤 | -22.8% | -12.6% |
| 曝光 | 95% | 100% |

**策略在風險調整後仍輸給 buy-and-hold；而且資料有缺口，不能當結論。**

## 10. 下一步

1. 抓 1–3 年 T86（或找官方歷史聚合資料）
2. 用官方類股指數取代成分股等權
3. next-open 執行
4. OOS / walk-forward
5. 再跟 buy-and-hold / random 比較
