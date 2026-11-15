# 資料目錄 Metadata 索引

> 日期：2026-11-15 ｜ 版本：0.38.0
> 索引：OpenAPI 143 endpoints + 6 個本地資料集 = 149 entries

## 1. 目的

避免每次重新判斷：

- 哪個 endpoint 有外資/法人資料？
- 這是 snapshot 還是可查歷史？
- 欄位是股數還是金額？
- 本地 T86 覆蓋到哪一天？
- 哪些資料可以補、哪些不能補？

## 2. 檔案

```text
data/catalog/
  catalog.jsonl   # metadata（可版控）
  catalog.db      # SQLite FTS5（不版控）
```

- `catalog.jsonl`：一行一個 dataset
- `catalog.db`：搜尋用，重建可從 jsonl/swagger 產生

## 3. Entry schema

```text
dataset_id
name
source
endpoint
method
tags[]
summary
fields[]        # name/type/description
history_mode    # snapshot / history / date-query / derived / static
query_params[]
update_frequency
coverage
license
last_verified
local_path
notes
```

## 4. 目前索引

### OpenAPI

143 個 endpoint，包含：

- `exchangeReport/MI_INDEX`：每日收盤行情（snapshot）
- `exchangeReport/STOCK_DAY_ALL`：上市個股日成交（snapshot）
- `indicesReport/MI_5MINS_HIST`：加權指數歷史
- `indicesReport/FRMSA`：寶島指數歷史
- `indicesReport/TAI50I`：台灣50歷史
- `exchangeReport/BWIBBU_ALL`：估值
- `exchangeReport/MI_MARGN`：融資融券
- `fund/MI_QFIIS_cat`：外資類股持股
- `opendata/t187ap03_L`：上市公司產業別
- `holidaySchedule/holidaySchedule`：交易日曆

### 本地

- `local.bars`
- `twse.t86`
- `twse.sector_flows`
- `local.intel_packet`
- `twse.holiday_schedule`
- `local.sectors`

## 5. 查詢

```bash
# 重建索引（抓官方 swagger）
python scripts/data_catalog.py build

# 搜尋
python scripts/data_catalog.py search 外資
python scripts/data_catalog.py search 歷史
python scripts/data_catalog.py search 指數

# 看單一資料集
python scripts/data_catalog.py show twse.t86

# 常用查詢範例
python scripts/data_catalog.py examples
```

`holidaySchedule` 目前只回 2027（民國116年），**不能用來校正 2023–2026 T86 缺漏**。

## 6. 已知限制

- OpenAPI **多為最新快照**，不代表可查歷史；`history_mode` 已標記。
- T86 不在 OpenAPI；本地 entry 標成 `date-query`，並註明 WAF。
- 搜尋目前用 SQLite FTS5 + 中文 substring fallback；不是語意搜尋。
- `catalog.json` 的 coverage 是 2026-11-15 稽核值，之後要重建更新。
- 只索引 metadata，不索引原始資料內容。

## 7. 為什麼不直接做向量索引

目前問題是「資料集/欄位檢索」，不是模糊語意搜尋。structured metadata + FTS 已經足夠，且可解釋、可驗證。

未來若加入新聞全文，再另外建 article index（timestamp/entities/source），不要跟 API metadata 混在一起。

## 8. 驗證

- 3 個 catalog 測試：swagger parser、local entries、中文搜尋/show
- 全測試 **149 passed**
