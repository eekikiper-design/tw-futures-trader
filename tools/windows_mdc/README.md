# Windows 富台指報價（永豐期貨 MDC 行情 API）

## 目的

取得「富台指（SGX TWN）」的「即時報價」，取代目前 macOS 上「凍結的 yfinance」，
根治價差假訊號問題。

## 背景

- 永豐期貨的「行情 API（MDC / libMDCApi.dll）」支援「國外期貨」即時報價（含 SGX 富台指）。
- 但它是 **Windows / Linux 專用**（libMDCApi.dll），macOS 不能跑。
- Shioaji（我們在用的）只有「國內期貨（台指期）」，沒有國外期貨。

## 檔案

- `spf_python_api.zip`：永豐期貨「PYTHON API_11506」（含 PyMdc 行情 + PySor 下單）。
- `mdc_test.py`：測試程式（登入 → 列交易所 → 訂閱富台指）。

## 在 Windows 上跑（步驟）

```text
1. 解壓縮 spf_python_api.zip 到一個資料夾（例如 C:\mdc）
2. 把 mdc_test.py 複製到 C:\mdc\（跟 PyMdcClient.py 同一層）
3. 安裝 Python（若還沒有）
4. 編輯 mdc_test.py，填 HOST / USER / PWD
   - USER/PWD：先試「永豐期貨帳號 + 登入密碼」
   - HOST：跟永豐期貨營業員拿「行情 API 主機位址」（ip:port）
5. 命令提示字元：
     cd C:\mdc
     python mdc_test.py
6. 看結果：
   - 登入成功 → 印出交易所清單 → 嘗試訂閱富台指
   - 有報價 → 記錄「交易所代碼 + 商品代碼」（例如 SGX.STWN.2612）
```

## 成功後

- 把「能訂閱到富台指報價的 交易所代碼 + 商品代碼」回報。
- 接著寫「富台指報價 HTTP 服務」：MDC 訂閱 → 開 HTTP 端點 → macOS 監控每分鐘抓價。

## 注意

- `libMDCApi.dll` 是 **x64**（PE header 實測 0x8664），不是 32 位元 → 用 **64 位元 Python**。
  本文件早先寫「32 位元」是錯的，已更正。
- MDC 帳密若無法登入，需跟永豐期貨申請「行情 API 權限」。

## 已驗證（2026-12-15）

| 項目 | 值 |
|---|---|
| 行情主機（正式） | `203.66.91.31:443` |
| 交易所代碼 | `SMX`（新加坡） |
| 商品根 | `TWN`（富台指 FTSE Taiwan）、`MTWN`（微型富台指）都在可訂閱清單 |
| 近月合約 | `TWN.2612` / `MTWN.2612`（下月 `*.2701`） |
| 帳密 | 由券商核發，不在此 repo |

**接線**：`spf-twn/twn_quote.py` 每筆報價寫 `quote.json`，`scripts/monitor_spread.py`
的 `fetch_twn_price()` 優先讀該檔（過期才回退 yfinance）。

**已知 bug 修復**：`PyMdcQuote.py` 原 `diff_rate = diff / reference_price`，
遇到 `reference_price == 0`（如近月 TWN.2612 無昨結價）會 `ZeroDivisionError`
導致整條報價鏈崩潰。已改為 `if reference_price else 0.0`。從本 repo 的
`spf_python_api.zip` 解壓後需套同樣修正。
