# TWSE 官方資料 adapter

> 日期：2026-11-14 ｜ 版本：0.32.0
> 範圍：類股指數 + 三大法人逐檔買賣超；只抓公開資料，不下單

## 1. 為什麼用 TWSE，不爬 Blave

Blave 的板塊頁把「TWSE 官方類股指數」與「法人個股聚合資金流」結合。我們直接接官方資料，避免：

- 依賴第三方網頁/登入
- 無法重現的資料
- 授權與爬蟲風險

## 2. 端點

### 類股指數

```text
https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX
  ?date=YYYYMMDD&type=IND&response=json
```

回傳 `tables[].fields` 與 `tables[].data`。我們用**欄位名稱**解析：

- `指數`
- `收盤指數`
- `漲跌點數`
- `漲跌百分比(%)`

不依賴固定 row/column index。

### 三大法人

```text
https://www.twse.com.tw/rwd/zh/fund/T86
  ?date=YYYYMMDD&selectType=ALL&response=json
```

回傳 `fields` / `data`。我們解析：

- `證券代號`
- `證券名稱`
- `外陸資買賣超股數(不含外資自營商)`
- `投信買賣超股數`
- `自營商買賣超股數`（官方彙總，不再加自行買賣/避險子欄位）
- `三大法人買賣超股數`（官方總計）

> 不要自己把外資自營商、自營商自行買賣、避險全部相加；T86 已提供彙總欄位。

## 3. 程式

- [`src/tw_futures/intel/twse.py`](../../src/tw_futures/intel/twse.py)：`TwseClient` / parser / aggregation
- [`scripts/twse_data.py`](../../scripts/twse_data.py)：CLI

```bash
python scripts/twse_data.py --date 2026-07-30
```

輸出：

```text
data/twse/2026-07-30/
  sector_indices.csv
  institutional.csv
  sector_flows.csv
raw/2026-07-30/
  sector_index.json
  t86.json
```

## 4. 2026-07-30 實測

```text
date=2026-07-30
indices=56
institutional_rows=1084
sector_flows=8

semiconductor  index=1361.31   chg%=0.25    net_shares=-43,872,125
electronics    index=2505.48   chg%=-0.34   net_shares=-59,727,827
finance        index=3112.75   chg%=1.49    net_shares=64,129,502
shipping       index=185.95    chg%=-0.61   net_shares=38,241,368
telecom        index=223.30    chg%=-0.24   net_shares=19,972,530
plastics       index=269.07    chg%=-0.04   net_shares=-26,584,186
steel_cement   index=116.76    chg%=None    net_shares=21,028,693
auto           index=294.81    chg%=2.11    net_shares=1,707,982
```

方向與 Blave 的「金融/航運流入、半導體/電子流出」大致一致。

## 5. 重要限制

- T86 是**股數**，不是金額；`net_value` 是用本地收盤價乘上股數的近似值。
- `外陸資` 不含外資自營商；我們保留官方欄位定義，沒有自行合併。
- 類股指數是 TWSE 官方指數； sector 的 `twse_index` mapping 在 `config/sectors.yaml`。
- T86 是盤後資料，不能拿來做當日盤中即時訊號。
- 資料日期若為非交易日，TWSE 可能回空/錯誤；adapter 會保留 `stat` 檢查。
- `SectorHeatMonitor` 已支援 `flow_mode`：
  - `price_volume`：原量價 proxy
  - `institutional`：20 日法人淨買超金額 ÷ 20 日成交金額
  - `blended`：0.6 × 價量 + 0.4 × 法人
- 目前 `data/twse/sector_flows.csv` 只有 6 個交易日（2026-11-02～11-09），所以預設 20-day lookback 會 fallback 價量；用 `--institutional-lookback 5` 可先看 5 日版本。
- 要完整 20 日，需先抓更多日期：
  `python scripts/twse_data.py --start 2026-10-01 --end 2026-11-13`

## 6. 下一步

1. 補滿 20 個交易日的 T86
2. 用官方類股指數取代成分股等權報酬
3. 再用 blended flow 做 sector rotation 回測
