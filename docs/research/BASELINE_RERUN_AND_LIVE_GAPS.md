> ⚠️ **本文件含 2026-11-18 以前的績效數字，已因全域 1 日 lookahead 失效。**
> 修正後結果見 [LOOKAHEAD_BUG.md](LOOKAHEAD_BUG.md) 與 [CORRECTED_EXPERIMENTS.md](CORRECTED_EXPERIMENTS.md)。

# Baseline 重測與 Backtest→Live 失靈因素

> 日期：2026-11-18 ｜ 版本：1.18.0

## 1. 契約調整 gap 驗證

- 33 檔有調整事件，共 29 個可比對跳空
- 原始連續合約調整日 |gap|：mean 6.85%、median 4.32%、max 68%
- 後向調整後 |gap|：mean/median/max 皆 0
- 殘留 |gap|>1%：0 筆

結論：`continuous_adj` 已消除除權息/增減資的價格跳空，但仍需注意後向調整「強制該日報酬為 0」的假設。

## 2. 目前最佳策略重測

策略：multi-market trend ensemble（DC 55/20、TSMOM 63/126、MA 20/60，等權，每市場 15% vol，組合 10%，2 bps，roll-adjusted）。

| 區間 | CAGR | Sharpe | MDD |
|---|---:|---:|---:|
| Full 2015–2026 | 17.61% | 2.129 | -6.60% |
| IS 2015–2021 | 18.58% | 2.236 | -5.29% |
| OOS 2022–2026 | 16.22% | 1.972 | -6.60% |

OOS 分年：

```text
2022 +6.2%、2023 +18.3%、2024 +16.2%、2025 +18.5%、2026 +16.8%
```

## 3. 實際成本（官方費率 + 滑價）

用 `fee_schedule.csv` 重算：

| target | 總報酬 | CAGR | Sharpe | MDD |
|---:|---:|---:|---:|---:|
| 10% | +214.7% | 11.96% | 1.70 | -6.65% |

2 bps 的 Sharpe 1.972 是樂觀值；實際成本下約 1.70。

## 4. Backtest 好但 live 可能失靈的因素

1. **成本/滑價低估**：2 bps 過於樂觀；GTF 實際 ~3.84 bps/邊。
2. **流動性/容量**：XIF/GTF 目標口數大，實際可能無法成交或衝擊大。
3. **換月與結算**：回測用 roll-adjusted；實盤換月時點、價差、結算價不同。
4. **每日 rebalance 假設**：回測 close-to-close；實盤用 IOC/限價，成交價有落差。
5. **vol target 用 20 日已實現波動**：實盤波動上升時，部位調整慢半拍。
6. **多重檢定**：B1/B2/A1/B6/C2/D1 多組測試；D1 exit5 是事後探索，selection bias 未排除。
7. **regime**：OOS 2022–2026 多空分明、趨勢友善；未經歷 2020 快熊 + 2018 震盪完整週期。
8. **模型假設**：無 borrowing 限制（做空指數期貨尚可）；未模擬價格跳空、漲跌停。
9. **營運風險**：斷線、重複下單、crash recovery、資料延遲；目前 live 未接。
10. **paper 代表性不足**：目前 paper 只有 TMF 1 口、權重誤差 6.7%，不等於多市場組合實盤。

## 5. 結論

- 回測表現是真實的歷史結果，但 Sharpe 2.13/1.97 是樂觀估計
- 實際成本後 Sharpe ≈1.70 較貼近 live 期望
- live 前必須：成本/滑價/換月/流動性/營運風險全數驗證
- 不能把 OOS Sharpe 1.97 當成 live 保證


## 6. 文件四大層面對照（[來源](https://docs.google.com/document/d/1rXge2Y_4VNnWf7IcYtVNRjGuwV5K6iHqm5Hy4_-5ZE0/edit)）

### A. 統計與模型建構偏差

| 因素 | 本專案狀態 |
|---|---|
| 多重檢定/數據窺探 | 已做 IS/OOS 切開、PBO/DSR；但 B1/B2/A1/B6/C2/D1 多組測試，D1 exit5 是事後探索，仍屬高風險 |
| 前視偏差 | 訊號 shift 1 日；財報/法人資料若有使用需 point-in-time（目前 B6 已 NO-GO） |
| 倖存者偏差 | universe 用 as-of 龍頭（已注意），但需再確認是否有下市剔除 |

### B. 市場微觀結構與執行摩擦

| 因素 | 本專案狀態 |
|---|---|
| 滑價/價差 | 成本模型有滑價 1 tick；實盤 IOC/限價有落差，未量測 |
| 市場衝擊 | XIF/GTF 目標口數大，容量風險高；未測 impact |
| 成交機率/佇列 | 回測假設觸價即成交，未模擬 queue/adverse selection |
| 延遲 | 低頻日線策略，延遲影響較小；但換月/rebalance 仍需注意 |

### C. Regime shift 與 Alpha 衰退

| 因素 | 本專案狀態 |
|---|---|
| 非平穩 | OOS 2022–2026 趨勢友善；未經歷 2020/2018 完整週期 |
| 擁擠/同質化 | 均線/Donchian/TSMOM 是公開同質訊號，存在 crowding/stop-hunting 風險 |

### D. 防禦與驗證框架

| 檢核 | 本專案狀態 |
|---|---|
| Walk-Forward Analysis | 部分（D1 exit5 有 WF + PBO/DSR；baseline 未做完整 WF 選參） |
| 參數高原檢定 | 部分（B1/B2/D1/CVaR 有鄰值；未做系統 heatmap） |
| 蒙地卡羅/壓力測試 | **缺**（未做 bootstrap、雙倍滑價、漏單、vol 倍增） |
| Paper / 小資金實盤 | 部分（TMF 1 口 paper；無真實成交、無 implementation shortfall） |

## 7. 待補驗證（live 前）

1. baseline 完整 WF + 參數熱力圖
2. 蒙地卡羅：bootstrap 交易、雙倍滑價、隨機漏單、vol 倍增
3. Implementation shortfall：paper/live 成交價 vs 回測理論價
4. 容量/市場衝擊估算（XIF/GTF）
5. 倖存者與 point-in-time 資料再稽核
