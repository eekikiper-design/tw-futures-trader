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

## 8. 完整 2023–2026（FinMind 日線 + next-open）

FinMind 補齊 33 檔日線與法人資料後，重跑：

- 期間：2023-01-03 ～ 2026-11-13（932 個交易日）
- 價格：FinMind `TaiwanStockPrice` 日線
- 法人：FinMind 33 檔 × 932 天
- rebalance：每 5 個交易日
- 執行：next-open entry，持有期間 close-to-close
- 成本：5 bps × turnover

### 結果

| 指標 | 輪動 next-open | 輪動 close | Buy-and-hold |
|---|---:|---:|---:|
| 總報酬 | **+73.7%** | +45.2% | +88.5% |
| CAGR | 16.1% | 10.6% | 18.7% |
| Sharpe | 0.62 | 0.47 | 1.03 |
| 最大回撤 | -35.0% | -41.9% | -26.8% |
| 曝光 | 59.5% | 59.5% | 100% |
| 週轉 | 170 | 170 | 0 |

**全期仍輸給 buy-and-hold；next-open 比 close 好，但風險調整後較差。**

## 9. 熊市 window：輪動的優點

以 benchmark 最大回撤段為 window：

```text
2024-05-28（peak）～ 2025-04-09（trough）
```

| 策略 | 報酬 |
|---|---:|
| 輪動 next-open | **-3.3%** |
| Buy-and-hold | -26.4% |

同一 window 的原始 5 分 K 策略（2330）：

| 策略 | 報酬 |
|---|---:|
| `ma_cross` | -24.1% |
| `mean_reversion` | -25.1% |
| `market_profile_80` | -1.5% |
| `pbd_inspired` | -1.1% |
| `opening_range_breakout` | -5.6% |
| `range_reversal` | -0.6% |
| `rsi_kd_macd` | -10.1% |

### 判讀

- 輪動在熊市 window **明顯優於 buy-and-hold**（-3.3% vs -26.4%）。
- 但沒有優於所有原始策略：`range_reversal`、`pbd`、`market_profile_80` 在這個 window 更好。
- 原始策略是全期負報酬、樣本少；不能只用單一 window 說輪動全面較好。
- 輪動的優勢來自 **risk_off 時降低曝光**，不是選股 alpha。

## 10. 結論

- 輪動比原始 5 分 K 策略**絕對報酬好**（原始策略 2024–2026 全部負）。
- 輪動在熊市 window 有資金保護效果。
- 但全期仍輸 buy-and-hold，Sharpe 也較低。
- 最大回撤 -35%，不是安全資產。
- **目前仍不建議 live。**

## 11. 停損 / 移動停損

12% 移動停損：報酬 +65.4%、Sharpe 0.62、MDD -24.9%；無停損 +69.3%、Sharpe 0.60、MDD -35.2%。
詳見 [`SECTOR_STOPS.md`](SECTOR_STOPS.md)。

## 12. Walk-forward OOS

無停損 OOS：+22.1% vs 基準 +51.3%，Sharpe 0.40 vs 0.85。
加上 12% 移動停損後：固定 20/2 OOS +115.5%、Sharpe 1.07、MDD -20.4%。
詳見 [`SECTOR_WALKFORWARD.md`](SECTOR_WALKFORWARD.md) 與 [`EXIT_AND_SHORT_EVAL.md`](EXIT_AND_SHORT_EVAL.md)。

## 13. 下一步

1. 用官方類股指數取代成分股等權
2. walk-forward / OOS
3. 成本、滑價、契約層回測
4. 測 risk_off 曝光調整是否真的貢獻 alpha
5. 再比較輪動 vs 原始策略的風險調整績效
