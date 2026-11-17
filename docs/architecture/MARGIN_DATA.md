# 個股期貨保證金資料

> 日期：2026-11-17 ｜ 版本：1.08.0

## 1. 來源

- 官方端點：`https://openapi.taifex.com.tw/v1/SingleStockFuturesMargining`
- 授權：政府資料開放授權條款 第 1 版
- 網頁：https://www.taifex.com.tw/cht/5/stockMargining

## 2. 欄位

| 欄位 | 說明 |
|---|---|
| contract | 股票期貨英文代碼 |
| underlying_code | 標的證券代號 |
| name | 中文簡稱 |
| underlying_name | 標的證券 |
| group_level | 保證金級距 |
| clearing_rate | 結算保證金適用比例 |
| maintenance_rate | 維持保證金適用比例 |
| initial_rate | 原始保證金適用比例 |
| date | 資料日期（YYYYMMDD） |

## 3. 抓取

```bash
python scripts/fetch_margin_rates.py
```

輸出：

```text
data/margin/stock_margining.csv
data/margin/latest.json
```

## 4. 更新政策

- 保證金調整通常 3–6 個月一次
- Data Steward 每日檢查：
  - 落後 ≤90 天 → OK
  - 91–180 天 → WARN
  - >180 天 → CRITICAL
- WARN/CRITICAL 時由 Data Steward 跑 `fetch_margin_rates.py`

## 5. 使用

- Risk Manager 的保證金容量計算
- 帳戶 margin call / kill switch
- 成本模型 / 可用資金

目前尚未接回 Risk Manager，先完成資料層。

## 6. 備註

- `data/margin/` 已加入 .gitignore
- 資料重建用 `scripts/fetch_margin_rates.py`
