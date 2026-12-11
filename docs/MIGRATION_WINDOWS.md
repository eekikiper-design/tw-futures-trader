# Windows 遷移指南（tw-futures-trader）

把交易系統從 macOS 遷移到 Windows。核心原因：**富台指（SGX TWN）即時報價需用永豐期貨 MDC 行情 API（libMDCApi.dll，Windows/Linux 專用）**。

## 架構分工（遷移後）

```text
【Windows】
  - MDC 行情 API → 富台指（SGX TWN）即時報價
  - 可同時跑 Shioaji（台指期）+ 監控（monitor_spread.py）

【macOS（可保留）】
  - 若採「分離架構」，macOS 監控用 HTTP 抓 Windows 的富台指報價
  - 共用資料夾 0_Share-MM01 傳歷史資料
```

## 遷移步驟

### 1. 下載專案

```bash
git clone https://github.com/eekikiper-design/tw-futures-trader.git
cd tw-futures-trader
```

### 2. 建立 Python 環境

```text
⚠️ MDC 的 libMDCApi.dll 是「32 位元」→ 裝「32 位元 Python」
（若不是 32 位元，跑 MDC 會報「不是有效的 Win32 應用程式」）
```

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
pip install -e .            # 安裝 src/（tw_futures 套件）
pip install ruff mypy pytest  # 開發/檢核工具
```

### 3. 重建 .env

```text
複製 .env.example → .env，填入：
  SJ_API_KEY / SJ_SEC_KEY（Shioaji，永豐金證券 API 金鑰）
  TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID
  FINMIND_TOKEN（選配）
```

### 4. 轉移歷史資料（用共用資料夾）

```text
macOS 的 data/ 歷史資料 → 共用資料夾 0_Share-MM01 → Windows 的 data/

關鍵檔案：
  data/intraday/TXF_1min.csv（台指期 1 分鐘）
  data/sgx/twn/*.csv（富台指 1 分鐘，含換月）
  data/sgx/usdtwd_full.csv（匯率，含 usdtwd_daily.csv）
  data/sgx/spread_monitor.csv（監控流水，選配）
```

### 5. 排程：launchd → Windows 工作排程器

| macOS launchd | 程式 | 型態 | Windows 對應 |
|---|---|---|---|
| com.twfutures.spread-monitor | scripts/monitor_spread.py | 常駐 daemon | 啟動時執行（或服務） |
| com.twfutures.telegram-bot | scripts/telegram_bot.py | 常駐 daemon | 啟動時執行 |
| com.twfutures.watchdog-spread | scripts/watchdog_spread.py | 每 5 分鐘 | 工作排程器，每 5 分鐘觸發 |
| com.twfutures.watchdog | scripts/watchdog.py | 週期 | 工作排程器，對應週期 |

```text
工作排程器（Task Scheduler）設定範例：
  觸發程序：.venv\Scripts\python.exe
  引數：scripts\watchdog_spread.py
  開始於：C:\...\tw-futures-trader
  觸發：重複每 5 分鐘，無限期
```

### 6. MDC 富台指報價（Windows 專屬）

```text
1. 解壓縮 tools/windows_mdc/spf_python_api.zip
2. 填 tools/windows_mdc/mdc_test.py 的 HOST/USER/PWD
   （跟永豐期貨營業員申請「行情 API 權限 + 富台指訂閱」）
3. python mdc_test.py → 驗證能訂閱富台指
4. 成功後 → 寫「富台指報價服務」（HTTP 端點或寫共用資料夾）
```

### 7. 驗證

```bash
PYTHONPATH=src python -m pytest tests/ -q   # 測試全過
python -m ruff check scripts/ src/          # lint 全過
python scripts/monitor_spread.py --check    # 監控能跑
```

## 注意

- `data/`、`reports/`、`.env` 是 gitignored，不進 repo → 用共用資料夾轉移。
- 富台指即時報價接上後，先「觀察噪音是否減少」，再「重校門檻 2.5/1.5」（見 hard-constraints skill）。
- MDC 帳密需跟永豐期貨「申請行情 API 權限」，不是開箱即用。
