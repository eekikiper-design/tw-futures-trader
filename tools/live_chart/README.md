# live_chart — 即時行情 → K 線圖

> 狀態：**骨架可跑（資料源用 Yahoo 延遲報價）**｜2026-12-11
> 目的：先把「行情 → 1 分 K → 瀏覽器」這條線打通，之後換成 Shioaji / SPF 即時源時**不用改圖表**。

## 檔案

| 檔案 | 作用 |
|---|---|
| `feed.py` | 行情源 → 1 分 K，寫 `data/live/{symbol}_1m.json` + `.csv` |
| `server.py` | 唯讀 HTTP（`127.0.0.1:8790`）：`/`、`/api/bars`、`/api/symbols`、`/api/health` |
| `index.html` | lightweight-charts K 線 + 成交量，每 5 秒更新 |

## 快速開始

```powershell
# 1) 抓資料（另開一個終端機，持續執行）
python tools/live_chart/feed.py --symbol MTWN-Z26.SI

# 2) 開圖
python tools/live_chart/server.py
# 瀏覽器：http://127.0.0.1:8790
```

一次抓多個商品：

```powershell
python tools/live_chart/feed.py --symbol MTWN-Z26.SI --symbol TWN-Z26.SI --interval 20
```

## 資料源

| `--source` | 狀態 | 需要 |
|---|---|---|
| `yahoo` | ✅ 可跑（**延遲報價**） | 網路 |
| `csv` | ✅ 可跑（回放既有 CSV） | `--csv data/intraday/TXF_1min.csv` |
| `shioaji` | ⛔ 接口已留、未實作 | `SJ_API_KEY` / `SJ_SEC_KEY` |
| `spf` | ⛔ 接口已留、未實作 | 永豐期貨 host / user / pwd |

> `yahoo` 的資料**不可作為交易決策依據**（延遲且偶爾凍結；`monitor_spread` 的日盤已於 2026-12-15 改 MDC 即時價，yfinance 僅留夜盤回退）。
> 它的價值是：現在就能驗證整條管線與圖表；等 SPF 下來只換 adapter。

## 輸出格式

`data/live/{symbol}_1m.json`

```json
{
  "symbol": "MTWN-Z26.SI",
  "source": "yahoo",
  "updated": "2026-12-11T23:28:02+0800",
  "updated_epoch": 1796968082,
  "delay_note": "Yahoo 為延遲報價；非交易決策依據",
  "count": 211,
  "bars": [{"time": 1796967780, "open": 3114.0, "high": 3114.0, "low": 3114.0, "close": 3114.0, "volume": 12}]
}
```

`time` 是 UNIX 秒（lightweight-charts 要求），bar 以「右標記」表示。

## 設計約束

- **只讀**：server 不連行情、不下單、不寫檔。
- **不進 git**：`data/live/` 已加入 `.gitignore`。
- **不重複造圖表**：沿用 repo 既有的 `lightweight-charts@4.2.0`（與 `chart_tool.py`、`chart_live.py` 同版本）。
- **之後的位置**：這個資料夾是暫放；等 `src/tw_futures/data/quotes.py`（`QuoteSource`）建立後，`feed.py` 的來源層會併進去（見 `docs/architecture/CODE_MAP.md` §8 M3）。

## 已知限制

| 限制 | 影響 | 解法 |
|---|---|---|
| Yahoo 只有 SGX TWN/MTWN，**沒有 TXF** | 台指期那條腿抓不到 | 用 Shioaji（需金鑰） |
| Yahoo 延遲且會凍結 | 不能做即時訊號 | 接 SPF MDC |
| 沒有除權/換月調整 | 換月日 K 線會有跳空 | 之後用 `data/sgx/twn/twn_frontmonth.csv` |
| 沒有 backfill | 重開 feed 只補當日 | 用既有 1 分 K CSV 合併 |
