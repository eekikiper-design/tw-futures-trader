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

- `libMDCApi.dll` 是 32 位元 DLL，Windows Python 需用 **32 位元**版本
  （若報「不是有效的 Win32 應用程式」，請裝 32 位元 Python）。
- MDC 帳密若無法登入，需跟永豐期貨申請「行情 API 權限」。
