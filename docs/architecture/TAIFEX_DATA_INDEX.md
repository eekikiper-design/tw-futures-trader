# TAIFEX 資料索引

> 日期：2026-11-17 ｜ 版本：1.11.0
> 說明：用官方 OpenAPI 當索引，不爬 HTML nav。

## 1. 來源

- OpenAPI 規格：`https://openapi.taifex.com.tw/swagger.json`
- API 基底：`https://openapi.taifex.com.tw/v1`
- 端點總數：135（GET）

## 2. 用法

```text
swagger.json → 端點 → 分類 → 對應專案資料/優先序
```

資料更新後，以 swagger 為準；本檔只記「我們需要什麼、狀態」。

## 3. 分類與優先序

### P1：會直接影響交易正確性

| 端點 | 用途 | 狀態 |
|---|---|---|
| `SingleStockFuturesMargining` | 個股期貨保證金 | ✅ 已接 `fetch_margin_rates.py` |
| `ContractAdj` | 股票期貨契約調整（除權息/增減資） | ✅ 已接 `fetch_contract_adj.py` |
| `SSFAdjustedInfo` | 調整型契約資訊 | ✅ 已接 |
| `SSFRefferedOpeningPrice` | 調整開盤參考價 | ✅ 已接 |
| `FinalSettlementPriceSSF` | 股票期貨最後結算價 | ✅ 已接 `fetch_reference_data.py` |
| `SSFLists` | 股票期貨交易標的 | 部分（已有 universe） |
| `FuturesAndOptionsFeeSchedule` | 交易/結算費率 | ✅ 已接 `fetch_reference_data.py` |
| `PositionLimitEquity` | 交易人部位限制（個股） | ✅ 已接 `fetch_reference_data.py` |
| `TotalMarketPositionLimitForSingleStockFuturesAndEquityOptions` | 全市場部位限制 | ⬜ 待補 |

### P2：研究/regime 因子

| 端點 | 用途 | 狀態 |
|---|---|---|
| `MarketDataOfMajorInstitutionalTradersDetailsOfFuturesContractsBytheDate` | 三大法人各期貨契約（未平倉） | 候選因子 |
| `OpenInterestOfLargeTradersFutures` | 大額交易人未平倉 | 候選因子 |
| `DailyMarketReportFut` | 每日期貨行情（替代源） | 已有 raw，可備援 |

### 不必要（現階段）

- 選擇權（OptionsDelta、PutCallRatio、SSO 等）
- 鉅額交易（BlockTrade*）
- 匯率/黃金/利率類保證金與行情
- 期貨商財務（Income/FCM/NWPS 等）
- 造市者清單、結算會員名冊

## 4. 專案已覆蓋的資料

| 資料 | 來源 |
|---|---|
| 指數期貨日線（raw） | `data/taifex/raw`（futures_YYYYMM.csv） |
| 指數期貨連續合約 | `scripts/index_futures_continuous.py` |
| 股票期貨連續合約 | `scripts/taifex_continuous.py` |
| 流動性面板 | `scripts/futures_liquidity.py` |
| 個股期貨保證金 | `scripts/fetch_margin_rates.py` |

## 5. 下一步建議

依 P1 順序補：

1. `ContractAdj` + `SSFAdjustedInfo` + `SSFRefferedOpeningPrice`
   - 讓股票期貨連續合約在除權息/增減資後仍正確
2. `FinalSettlementPriceSSF`
   - 換月/結算對帳
3. `PositionLimitEquity`
   - Risk Manager 部位上限
4. `FuturesAndOptionsFeeSchedule`
   - 取代 cost_model 的硬編費率

## 6. 注意

- OpenAPI 回傳欄位以 swagger schema 為準
- 部分端點需要參數（如日期），以 swagger 為準
- 授權：政府資料開放授權條款 第 1 版
