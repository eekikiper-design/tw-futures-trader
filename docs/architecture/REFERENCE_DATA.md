# 參考資料（結算價 / 部位限制 / 費率）

> 日期：2026-11-17 ｜ 版本：1.13.0

## 1. 來源

- `FinalSettlementPriceSSF`
- `PositionLimitEquity`
- `FuturesAndOptionsFeeSchedule`

## 2. 抓取

```bash
python scripts/fetch_reference_data.py
```

輸出：

```text
data/reference/
  final_settlement_price_ssf.csv
  position_limit_equity.csv
  fee_schedule.csv
  latest.json
```

## 3. 內容

- 最後結算價：換月/結算對帳
- 部位限制：自然人/法人/造市者上限
- 費率：交易經手費、結算費、交割費、期交稅率

## 4. 更新政策

Data Steward 每日檢查 `latest.json` fetched_at：

- ≤45 天 OK
- 46–120 天 WARN
- >120 天 CRITICAL

## 5. 下一步

- 費率接回 `cost_model` / `constants`
- 部位限制接回 Risk Manager
- 結算價接回換月/對帳
