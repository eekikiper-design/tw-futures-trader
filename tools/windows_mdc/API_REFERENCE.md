# MDC 行情 API — 可用資料／權限／常數 參考

> 2026-12-15｜整理自官方技術文件 + 本機實測（`spf-twn`）
> 官方文件（日盛期貨，與永豐同一套 `libMDCApi.dll`）：
> - 總索引（llms.txt）：https://jihsunfutures.gitbook.io/mdcapi/llms.txt
> - 資料結構（八）：https://jihsunfutures.gitbook.io/mdcapi/bac-c++-c-gong-yong-zi-liao-jie-gou.md
> - C 函數庫（九）：https://jihsunfutures.gitbook.io/mdcapi/jiuc-han-shu-ku.md
> - 常數資料（七）：https://jihsunfutures.gitbook.io/mdcapi/qic-c++-cchang-shu-zi-liao.md
> 本機：`C:\Users\Public\tw-futures-trader\mdcapi_0.9.14.10\MDC開發技術文件.pdf`（同一份）

---

## 0. 一句話

這是**行情（Market Data）API，不下單**。能力：即時報價（成交 + 20 檔委託簿）、快照查詢、商品檔（規格/交易時段/價格檔位）、**歷史資料回補（Tick／20 檔／K 線）**、連續月。

---

## 1. 連線與帳號

| 項目 | 值（本機實測） |
|---|---|
| 正式行情主機 | `203.66.91.31:443` |
| 交易所代碼 | `SMX`（新加坡） |
| 可訂閱商品根 | `TWN`（富台指）、`MTWN`（微型富台指）＋其他海外商品 |
| 近月合約 | `TWN.2612` / `MTWN.2612`（次月 `*.2701`） |

**連線狀態碼（ConnectionState）**：1 連線中 → 3 交握成功 → 4 登入中 → 5 登入成功 → 6 下載資源 → **20 就緒可交易**；`>=30` 失敗（30 登入失敗／31 資源失敗／32 關閉／33 被踢）。

---

## 2. 資料結構（API 能給什麼）

### 2.1 即時行情（QuotationPtr = Basic + Deal + Depth）

| 結構 | 欄位 | 我們用到 |
|---|---|---|
| **Basic（靜態）** | 交易時段狀態 TsState、交易日期、**漲停/跌停價**、結算價、昨結算、昨收、昨未平倉、收盤價、參考價、UTC | 只用了 `ReferencePrice`、`TsState` |
| **Deal（成交）** | 最新價、開盤、最高、最低、現量、總量、**成交金額/總金額**、**未平倉量**、買賣價量、交易狀態、場外量 | 只用了 `LastPrice`、`Volume` |
| **Depth（委託簿）** | **買賣各 20 檔**（價＋量） | 只用第 1 檔 bid/ask |

→ 即時資料其實有 **20 檔深度 + OHLC + 未平倉 + 漲跌停**，我們目前只抓 1 檔 + 最新價。要做真實滑價／流動性 gate，直接把 Depth 全 20 檔接進來即可。

### 2.2 商品檔（Commodity / CommodityRoot）

| 結構 | 欄位 |
|---|---|
| **Exchange** | 交易所代碼、名稱、下單類別 |
| **CommodityRoot（品種）** | 品種代碼、名稱、**契約乘數**、**貨幣**、**交易時段列表**、**價格檔位(tick)列表**、手續費、交易稅、最小單位股數 |
| **Commodity（契約）** | 商品代碼、交割月、上市日、結算日、第一/第二通知日、最後交易日、履約價、價格檔位 |

→ 這份可以拿來做**自動建契約規格表**（乘數、tick、交易時段），不必手寫 `constants.py`。

### 2.3 歷史資料回補（HistoryResponse = Tick / Depth / Candlestick）

| 類型 | RespDataType | 欄位 |
|---|---|---|
| **Tick（逐筆）** | 1 | 日期、時間、成交價、單量、金額、價位在委託簿位置、狀態 |
| **Depth（20 檔歷史）** | 2 | 時間戳 + 買賣 20 檔價量 |
| **Candlestick（K 線）** | 3 | 開高低收、總量、總金額、**未平倉、上漲/平盤/下跌筆數與量**、狀態 |

→ **富台指歷史可改用 API 直接回補**（分 K／日 K），含未平倉與漲跌筆數；比 SGX 官網下載快，且不用自己聚合 tick。

### 2.4 其他

| 結構／函式 | 內容 |
|---|---|
| **ContinuousCode（連續月）** | 連續月商品、現在參考碼、下次切換碼、切換時間 → 自動換月 |
| **TradeSession_List** | 交易時段（T 日/T-1/T+1 偏移）→ 判斷盤別 |

---

## 3. 權限（`mdca_get_account_info`）

登入後呼叫 `mdca_get_account_info` 回傳 `Key: Value` 字串：

| Key | 意義 |
|---|---|
| `ID` / `Name` | 登入帳號 / 使用者名稱 |
| `Expire` | 使用到期日 |
| `Exchange` | `Exch,Bound,Days,Minutes,Ticks,Depths`：支援交易所、**可訂閱上限**（-1=無限制）、**日線/分線/Tick/Depth 可回補的極限日期** |

→ 這是「能回補到多早」的**唯一官方來源**，也是判斷「能不能用 API 取代 SGX 下載歷史」的關鍵。**已實測（見 §6）。**

### 3.1 本機實測結果（2026-12-15，帳號 P120999583）

`mdca_get_account_info` 回傳 19 個交易所，全部 `Bound=800`（可訂閱 800 商品）。以 **SMX（新加坡）** 為例：

| 欄位 | 值 | 意義 |
|---|---|---|
| Bound | 800 | 可訂閱商品數上限 |
| Days | `19990731` | 日線可回補到 1999-07-31（很深） |
| Minutes | `20251215` | **分線只能回補到 2025-12-15（約 1 年）** |
| Ticks | `20261212` | Tick 只回補到 2026-12-12（約 3 天） |
| Depths | `20261212` | Depth 只回補到 2026-12-12（約 3 天） |

> **結論**：API 的**日線回補很深（可到 1999）**，但**分線只約 1 年、Tick/Depth 只約 3 天**。
> 所以「用 API 取代 SGX 下載」只能補**近一年分線 + 近 3 天 tick**；
> 既有 6 年（2021–2026）富台指 1 分 K 仍要靠 SGX 官網下載或舊 CSV 轉移。

---

## 4. 關鍵常數（供程式用）

| 常數 | 值 |
|---|---|
| `Mdcm_DT_Tick` / `Depth` / `Minute` / `Day`（歷史查詢 DataType） | `0x0001` / `0x0002` / `0x0004` / `0x0008` |
| `Mdcs_RDT_Tick` / `Depth` / `Candlestick`（回應類型） | `1` / `2` / `3` |
| `Mdca_QT_Deal` / `Depth` / `All`（訂閱類型） | `1` / `2` / `0xFFFFFFFF` |
| `Mdca_CS_Complete`（連線就緒） | `20` |
| `Mdca_R_Success` / `<0 失敗` | `0` / 負值 |
| `Mdcs_TSS_*`（交易時段狀態） | Stop 0 / Start 1 / Clear 2 / **Open 3** / Close 4 / PreOpen 5 / Suspend 6 / Void 8 / Remove 9 |
| `Mdcs_TZ_Local` / `Utc`（歷史時區） | `0` / `1` |

---

## 5. Python 綁定覆蓋（spf-twn）

### 5.1 已綁（官方 PyMdcApiC.py + PyMdcClient.py）

函式：`initial/terminal`、`connection_create/start/close`、`commodity_request`、`quotation_subscribe/unsubscribe/request`、`history_request/history_unsubscribe`。
結構：`MdcsQuoteBasic/Deal/Depth`、`MdcsQuotation(Response)`、`MdcsRequestArgument`、`MdcsHistoryResponse`、`MdcsTick/Depth/Candlestick`、`MdcsExchange/CommodityRoot/Commodity(Response)`、`MdcsContinuousCode`、`MdcaListener`。

### 5.2 缺（C 有、Python 尚未包，已補於 `mdc_ext.py`）

| 函式 | 用途 | 狀態 |
|---|---|---|
| `mdca_get_account_info` | 查帳號權限／回補極限／訂閱上限 | ✅ 已補 |
| `mdca_get_last_errmsg` | 取最後錯誤訊息 | ✅ 已補 |
| `mdca_get_continuous` | 連續月資訊 | ⬜ 待補 |
| `mdca_pricescale_*` | tick 檔位換算（上下 N 檔、10/32/64 進制格式化） | ⬜ 待補 |
| `mdca_free` | 釋放 API 回傳的資源指標 | ✅ 已補 |

---

## 6. 實測記錄

| 項目 | 結果 |
|---|---|
| 登入 | ✅ `state=20 Environment ready` |
| 商品根清單 | ✅ SMX 含 `TWN`、`MTWN` |
| 即時報價 | ✅ `MTWN.2612` / `TWN.2612` bid/ask/成交價每秒跳動 |
| 20 檔深度 | ⬜ 未接（bind 已備好） |
| 歷史 K 線回補 | ✅ 已測：`history_request`（dtype=4 分K、dock_value=1）回傳 1 分 K（OHLCV），見下 |
| 帳號權限／回補極限 | ✅ 已測：分線 1 年、Tick/Depth 3 天、日線到 1999（見 §3.1） |

### 6.1 歷史回補實測（2026-12-15）

`mdca_history_request`（`DataType=DT_MINUTE=4`、`DockValue=1`、`TimeZone=Local`）成功回傳 1 分 K：

```
[history_request] rc=0 rid=2 SMX.TWN.2612 dtype=4 20261212~20261212 dock=1
[history] RespDataType=3 Count=312
20261212 00:00  O=3169.25 H=3169.25 L=3167.25 C=3168.50 V=9
20261212 00:01  O=3170.00 H=3172.00 L=3169.00 C=3170.75 V=19
...（每分鐘一根）
20261212 05:15  O=3189.50 H=3191.00 L=3188.75 C=3191.00 V=8
```

**要點**：
- `RespDataType=3` = Candlestick，欄位 OHLC + 總量 + 未平倉 + 漲跌筆數量。
- **必須查「當月主力合約」**：查遠月 `TWN.2701` 只回 4 根（流動性極低），查近月 `TWN.2612` 回 312 根。
- **時段歸屬**：夜盤 `00:00–05:15` 屬「前一交易日」的 T+1 盤；日盤 `08:45–13:50` 另屬當日。抓全日要按時段/交易日切分，別把一個 Date 當成一整個交易日。
- 分線可回補到 `20251215`（約 1 年，見 §3.1）。
| 除零 bug | ✅ 已修（`PyMdcQuote.py` reference_price==0） |

---

## 7. 待辦（下一步）

1. 寫「API 分線回補」腳本：`history_request` → 寫成 `data/sgx/twn/twn_1min.csv` 的 append（補近 1 年、主力月逐月拼接）。
2. 接 20 檔深度 → 滑價／流動性 gate。
3. 補 `get_continuous` → 自動換月。
4. 補 `pricescale_*` → tick 上下檔換算。
