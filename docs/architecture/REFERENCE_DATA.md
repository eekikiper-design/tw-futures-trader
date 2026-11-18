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

## 5. 整合狀態

- 費率 ✅ 已接回 `scripts/cost_model.py`（`tw_futures.costs`）
- 部位限制 ✅ 已接 `tw_futures.limits` → `RiskManager.screen_entry`（自然人部位限制股數 ÷ 乘數 = 口數上限）
- 結算價 ✅ 已接 `tw_futures.settlement` + `scripts/settlement_check.py`

`src/tw_futures/costs.py` 提供：

```python
from tw_futures.costs import per_side_fee_twd
per_side_fee_twd("TX", notional, broker_commission)
```

`constants.py` 的硬編值保留為 fallback。

部位限制：

```python
from tw_futures.limits import position_limit_contracts
position_limit_contracts("1303", 2000)  # 8000 股 / 2000 = 4 口
```

已接進 `RiskManager.screen_entry`，與 risk/margin/fixed 口數取最小值。

結算價：

```python
from tw_futures.settlement import settlement_price
settlement_price("CDF", "202610")
```

對帳：

```bash
python scripts/settlement_check.py
```

輸出 `reports/settlement_check/check.csv`，比較連續合約到期收盤價 vs 最後結算價。
