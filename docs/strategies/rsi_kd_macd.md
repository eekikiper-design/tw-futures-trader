# RSI / KD / MACD baseline 策略

> 日期：2026-11-13 ｜ 版本：0.22.0 ｜ 狀態：baseline，未達上線標準

## 規則

使用 FeatureStore 的 shared RSI / KD / MACD / ATR。

### reversion（預設）

多單：

1. RSI 由下往上穿越 `rsi_oversold`（必要觸發）
2. KD 黃金交叉（K 由下往上穿 D）
3. MACD histogram 改善（> 前一根）
4. 三項中至少 `min_confirmations`（預設 2），且第 1 項必須成立

出場：RSI >= `rsi_exit` 或 K >= `kd_overbought`。

### momentum

多單：

1. MACD histogram 由負轉正
2. RSI > 50
3. K > D

出場：MACD histogram < 0。

### 風控

- 停損 = ATR × `atr_stop_mult`（預設 2.0）
- 停利 = 停損 × `rr`（預設 1.5）
- 預設只做多；`allow_short=True` 才有空單鏡像

## 參數

| 參數 | 預設 |
|---|---|
| `mode` | reversion |
| `rsi_period` | 14 |
| `rsi_oversold` | 30 |
| `rsi_overbought` | 70 |
| `rsi_exit` | 55 |
| `kd_period` / `kd_smooth` | 9 / 3 |
| `kd_overbought` | 80 |
| `macd_fast/slow/signal` | 12 / 26 / 9 |
| `atr_stop_mult` | 2.0 |
| `rr` | 1.5 |
| `min_confirmations` | 2 |

## 回測結果（2330 QFFR1，5 分 K，2023-01 ~ 2026-11）

| 模式 | 交易數 | 勝率 | 總報酬 | 最大回撤 | PF | 成本 |
|---|---:|---:|---:|---:|---:|---:|
| reversion | 475 | 23.2% | **-47.1%** | -48.0% | 0.18 | 118,444 |
| momentum | 1,056 | 9.9% | **-91.6%** | -91.6% | 0.05 | 233,954 |

**結論：兩個 baseline 都沒有 edge，不需要調參。**

## 已知問題

- reversion 原本允許「KD + MACD」在沒有 RSI 觸發時進場，已修正為 **RSI 觸發必須成立**；修正後交易數由 1,158 降到 475，但仍為負。
- momentum 進場次數過多，成本 233,954。
- 尚未做 IS/OOS 切分與 WF；目前是全期 baseline。
- 停損/停利固定 ATR；尚未做成本/RR 最佳化（也不建議在沒有毛利 edge 時做）。

## 下一步

- 不要把這個策略上 paper/live。
- 若仍要研究 RSI/KD/MACD，先改善 entry（例如加入 trend filter、時間窗、量能），並用 IS/OOS 驗證。
- 或回到系統層：ExecutionKernel / dashboard E2E。
