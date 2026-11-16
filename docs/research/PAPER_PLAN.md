# 3 個月 Paper 計畫

> 日期：2026-11-16 ｜ 版本：0.87.0
> 資本：2,000,000 TWD ｜ 市場：TMF ｜ 狀態：paper only

## 1. 期間

```text
開始：2026-11-16
結束：2027-02-16
期間：3 個月
```

## 2. 每日流程

```text
18:30 Data Steward
18:40 Paper Signal
18:45 Ops Monitor
18:50 Risk Manager
```

1. 18:40 Paper Signal 自動跑 `scripts/paper_daily.py`
2. Data Steward / Ops Monitor / Risk Manager 自動檢查
3. 記錄目標單、參考價、目標/實際權重、口數
4. 有成交時補 `--fill-price`

## 3. 目前部位

```text
TMF SELL 1 口
target_weight = -24.86%
actual_weight = -18.16%
weight_error = +6.70pp
notional = 363,271 TWD
```

2M 資本下 1 口權重誤差在 10% 限制內，Risk Manager 目前 OK。

## 4. 提前檢視

可在 **6 週**（2027-01-02 左右）做一次 early review：

- 資料健康
- paper vs 回測
- 滑價
- Risk Manager
- 是否出現執行/資料異常

但 early review **不等於 live 批准**。

## 5. 是否可以縮短 Paper 期間？

可以縮短「檢視」，不建議縮短「live 門檻」。

最短建議：

```text
Early review：6 週
Live gate：3 個月
```

不建議低於 6 週，因為：

- TMF 歷史只有 2024-07 後
- 1 口權重誤差大
- 交易樣本還不足
- 需要觀察 roll、滑價、資料延遲

## 6. Live 門檻

必須同時符合：

- Paper 滿 3 個月
- 至少 30 筆 paper 交易
- Data Health 無未處理 CRITICAL
- Risk Manager 無未處理 BREACH
- paper vs 回測 Sharpe 差異 <0.3
- 滑價紀錄可接受
- 期貨戶與 Execution Officer 就緒
- 你書面批准

## 7. 目前狀態

- 資本：2,000,000
- 風險上限：MDD 10%、gross 1.0x、weight error 10%
- 券商：證券戶已開、永豐期貨開戶中
- 資料授權：FinMind Free（個人研究）
- Live：暫不批准
