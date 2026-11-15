# 整體研究整理與後續方向

> 日期：2026-11-15 ｜ 版本：0.46.0
> 範圍：台股股票期貨、板塊輪動、停損/停利、牛熊 regime
> 狀態：研究進行中；尚未 live

## 1. 目前證據總表

| 研究 | 期間 | 結果 | 判定 |
|---|---|---|---|
| 7 個 5 分 K 單標的策略 | 2023–2026 | 扣成本後全部負 | **No edge** |
| 5 分 K + fixed-margin sizing | 2024–2026 | 全部負 | **No edge** |
| 日線 multi-symbol momentum | 2023–2026 | 正報酬但輸 buy-and-hold | 主要是 beta |
| 板塊輪動（daily, next-open） | 2023–2026 | +73.7% vs +88.5% | 全期輸大盤 |
| 板塊輪動 + 12% trailing | 2023–2026 OOS | +115.5% / Sharpe 1.07 / MDD -20.4% | 有潛力，但樣本偏多頭 |
| 2018/2020/2022 熊市 OOS | 2015–2022 | 2018 0%、2020 -10.7%、2022 -1.7% | **不穩定** |
| 空 MTX overlay | 2023–2026 | +43.5% vs +73.7% | **无效** |
| T86 vs FinMind | 124 天 overlap | 4 欄位完全相等 | 資料可信 |

## 2. 牛市：有效/無效的因素

### 有證據支持

1. **低頻 > 高頻**
   - 5 分 K 全部被成本吃掉
   - 日線 20 日 rebalance 的 OOS 明顯優於 5/10 日
2. **相對強勢龍頭**
   - 龍頭需 `close > SMA20`、`ret20 > 0`
   - 2024–2026 絕對報酬優於原始 5 分 K 策略
3. **板塊資金流 / 廣度**
   - blended score 能把資金集中在少數板塊
   - 但尚未隔離「法人流」相對「價量」的增量 alpha
4. **12% 移動停損**
   - 2023–2026 OOS：無停損 +42.1% → +115.5%，MDD -45.8% → -20.4%
   - 8%/12%/15% 都優於無停損；12% 在樣本內最好

### 沒有證據支持

- 板塊輪動能穩定打敗 buy-and-hold
- 5 分 K 日內策略有成本後 alpha
- 空 MTX 能改善熊市
- 固定 12% 停損（反而傷害績效）

## 3. 熊市：有效/無效的因素

### 有證據支持

1. **risk_off 降曝光 / 現金**
   - 2024-05～2025-04：輪動 -3.3% vs 基準 -26.4%
   - 2018：0% vs -11.7%
   - 2022：-1.7% vs -18.2%
2. **12% trailing stop**
   - 降低 MDD，但 2020 仍無法避免 -10.7%
3. **max hold 10 天**
   - 2023–2026 OOS MDD 可降到 -13.6%
   - 但報酬從 +115.5% 降到 +81.1%

### 沒有證據支持 / 失靈

- **2020 反彈型熊市**：輪動 -10.7%，基準 +25.2%
- **空 MTX**：全期與熊市 window 都沒有幫助
- **固定停損**：提高停損頻率、傷害報酬
- **空個股龍頭**：尚未测試

### 關鍵洞察

> 熊市不是單一 regime。
> 2018/2022 是「下跌趨勢」，現金/停損有效；
> 2020 是「急跌後快速反轉」，risk_off 太慢、空單會受傷。

## 4. 牛市/熊市是否需要不同方向策略？

**需要，但目前只證明了「多/現金」切換，沒有證明「多/空」切換。**

### 多頭

- 做多強勢板塊龍頭
- 20 日 rebalance
- 龍頭 relative strength + 板塊 inflow
- 12% trailing
- max hold 10（低迴撤版）

### 熊市

- 第一層：降曝光 / 現金（目前有效但會錯過 2020 反彈）
- 第二層：快速 re-entry（尚未實作）
- 第三層：弱勢龍頭空單（尚未测試；空 MTX 已失敗）

### 不建議

- 直接把多頭策略反向做空
- 用 MTX 空單當萬能避險
- 在 risk_off 期間固定空 50%

## 5. 停利方案

目前只有：

- 12% trailing stop
- max hold 10/20/40
- rebalance 換股
- 沒有固定停利、沒有分批出場

### 已驗證

| 方案 | 效果 |
|---|---|
| 12% trailing | MDD 明顯改善，Sharpe 小升 |
| 固定 12% | 傷害報酬 |
| max hold 10 | MDD 最低，但報酬下降 |
| max hold 20/40 | 對 20 日 rebalance 幾乎無效 |

### 尚未驗證

1. 固定 RR 停利（1R/2R/3R）
2. 板塊 score 轉弱就出場（不等 rebalance）
3. 龍頭 relative strength 轉弱就換股
4. 分批停利（50% at 1R，剩下 trailing）
5. 更強勢板塊龍頭的 roll（leader rotation）

## 6. 目前建議參數（研究版）

```text
flow_mode = blended
rebalance_days = 20
confirm_days = 2 或 3
stop_loss_pct = 0.12
trailing_stop_pct = 0.12
max_hold_days = 10（低迴撤版）
max_total_positions = 3
max_per_sector = 1
execution = next_open
cost = 5 bps
```

但這不是 live 參數；2015–2022 的 2020 反例仍在。

## 7. 後續研究方向（優先順序）

### P0：資料與 universe 修正

1. ✅ 用 **TAIEX / MTX 歷史** 取代 2330 當市場 proxy
   - MTX 2,890 天、143 次 roll
   - 2018/2020/2022 結果與 2330 proxy 幾乎相同；2020 失效不是 proxy 造成
2. ✅ 近似 as-of universe 已完成：272 檔期貨候選、20 日成交金額選龍頭
   - 與今天的龍頭每板塊只重疊 1.31/3（約 44%）
   - 2015–2022 as-of +101.8%、Sharpe 0.68、MDD -27.1%
   - 今天的龍頭 +134.6%、Sharpe 0.76、MDD -33.6%
   - **selection bias 很大，今天的名單不能直接回測**
3. ⚠️ MTX roll 已建模；**個股期貨 roll 尚未**
4. 官方類股指數尚未整合

### P1：因子拆解

1. price-only vs institutional vs blended 的增量
   - 初步：as-of 2015–2022，price-only +101.8%、Sharpe 0.68；blended +54.2%、Sharpe 0.42
   - **法人流 overlay 在此近似設定下沒有增量 alpha**
   - 仍需完整板塊法人流（非 top3 龍頭）驗證
2. 板塊 score / 龍頭 relative strength / 停損的 alpha 歸因
3. 牛熊 regime 互動項
4. 2020 反彈期間的快速 re-entry

### P1.4：Regime 設計（已驗證）

- 最佳折衷：`close > SMA100` + `SMA100` 近 10 日上升
- 2015–2022 +78.0%、Sharpe 0.50、MDD -24.9%
- 純 SMA100：+87.5%，但 MDD -34.2%
- 三態 + 3 日確認 + buffer：過度過濾，只剩 +35%
- TAIEX regime 優於 MTX：+97.4% vs +78.0%
- 雙確認 AND 過度過濾：+82.6%
- 建議 TAIEX 為主、MTX 為輔
- **但 2024–2026 OOS：dynamic re-entry 失效**
  - 固定 20 日 + 每日出場 +30.4%
  - dynamic MTX +16.7%
  - dynamic TAIEX -23.3%
- Recovery 50% 部位：
  - 2015–2022 +69.9% → +93.7%
  - 2024–2026 OOS +30.4% → +42.8%
  - 2022 -13.5% → -9.4%
- 2015–2026 全期：策略 +214.8%、CAGR 10.5%、Sharpe 0.62、MDD -23.9%
- 同期 TAIEX +615.2%、CAGR 18.7%、Sharpe 1.03、MDD -28.6%
- **防禦型策略，牛市參與不足**
- 詳見 [`FULL_PERIOD_VALIDATION.md`](FULL_PERIOD_VALIDATION.md)

### P1.5：Re-entry（已確認必要性）

- 2020：5 日 +63.1%、20 日 +3.5%
- 2024–2026：5 日 +26.6%、20 日 +115.5%
- **單一 rebalance 速度不夠，需 regime-dependent re-entry**
- 詳見 [`REENTRY_NECESSITY.md`](REENTRY_NECESSITY.md)
- 每日出場：固定 20 日 +61.9%
- 隔日 re-entry + 20 日龍頭：+87.5%、Sharpe 0.53、MDD -34.2%（目前最佳總報酬）
- fast window（同一組龍頭 5 日重平衡）：+70.9%，仍否決

### P2：出場與停利

1. 固定 RR 停利
2. 板塊 score 轉弱即出場
3. 龍頭 relative strength 轉弱即換股
4. 分批停利 + trailing
5. leader rotation vs 固定 20 日 rebalance

### P3：空方

1. 弱勢板塊龍頭空單
2. 空單停損/回補規則
3. 借券/流動性/保證金
4. 只在確認下跌趨勢，不接反彈

## 8. 目前結論

- **不是沒有策略，而是還沒有一個在牛熊都穩定的策略。**
- 板塊輪動 + 12% trailing 在 2023–2026 很強，但 2020 失效。
- 熊市保護在 2018/2022 有，2020 沒有。
- 空 MTX 不成立。
- 停利仍需研究，現在只有 trailing/max hold。

**下一步不是調參，而是把 universe / regime / 停利 / 空方拆開驗證。**
