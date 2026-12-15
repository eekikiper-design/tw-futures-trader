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
⚠️ 必須「64 位元」Python。

經 PE header 實測：libMDCApi.dll / libns.dll / SorApi.dll 都是 x64（machine 0x8664）。
→ 32 位元 Python 載入時會報「不是有效的 Win32 應用程式」。
→ 而且 shioaji 官方只發 win_amd64 wheel（沒有 win32），32 位元連 pip install 都會失敗。

先確認：
  python -c "import platform; print(platform.architecture())"    # 必須 64bit
```

```powershell
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
pip install .                  # 安裝 src/（tw_futures 套件）
pip install ruff mypy pytest   # 開發/檢核工具
```

> ⚠️ **用 `pip install .`，不要用 `pip install -e .`**
> 實測：repo 在 `C:\Users\...\OneDrive\Documents\...` 這種長路徑時，editable 安裝會失敗
> （`error: [WinError 3] 系統找不到指定的路徑` → `dependency_links.txt`）。
> 原因是 setuptools 的 editable 暫存路徑加上 repo 路徑超過 Windows 260 字元上限。
> 三個解法（任一）：① 用 `pip install .`；② repo 移到 `C:\trading\` 這類短路徑；③ 開啟長路徑支援。

> 若出現 `ZoneInfoNotFoundError: Asia/Taipei` → `pip install tzdata`（Windows 沒有系統 tz 資料庫）。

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
  data/sgx/twn/twn_1min.csv（富台指 1 分鐘，含換月）   ← 確認是 .csv，不是只有 .bak
  data/sgx/twn/twn_frontmonth.csv（換月日）
  data/sgx/usdtwd_full.csv（匯率，含 usdtwd_daily.csv）
  data/sgx/spread_monitor.csv（監控流水，選配）
```

> ⚠️ **先確認主檔存在**：2026-12-11 檢查時，Windows 這份只有
> `twn_1min.csv.bak_20261203_180859`，**沒有 `twn_1min.csv`**。
> `backtest_5min_spread.py` 讀的是 `twn_1min.csv`，缺檔會直接噴 `FileNotFoundError`。
> 搬之前先在 macOS 上 `ls -l data/sgx/twn/` 確認。

> ⚠️ **pull 會刪掉舊資料**：`data/` 在 commit `bb887b2` 被移出版控。
> 若你的 clone 已經有舊版（含被追蹤的 data/），`git pull` 會把這些檔案**從工作區刪除**。
> 請先：`xcopy data D:\backup\data /E /I` 或整個資料夾複製一份，再 pull。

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

**三個必改的預設值**（沒改就會出錯）：

| 設定 | 預設 | 要改成 | 為什麼 |
|---|---|---|---|
| `WorkingDirectory`（開始於） | 空白 → `C:\Windows\System32` | 專案根目錄 | 這些腳本全用相對路徑，CWD 錯就找不到 `config/`、`data/` |
| `ExecutionTimeLimit` | **PT72H** | `PT0S`（無限期） | 常駐 daemon 會在 3 天後被排程器砍掉 |
| `RestartOnFailure` | 無 | 每 1 分鐘、999 次 | 取代 launchd 的 `KeepAlive` |

**兩支常駐 vs 兩支一次性**（不要包錯）：

- `monitor_spread.py --daemon`、`telegram_bot.py` → **常駐**（可搭配 `.cmd` 迴圈或 `RestartOnFailure`）
- `watchdog_spread.py`、`watchdog.py` → **跑完就結束**，用排程器定期觸發即可；**不要**用 `while` 迴圈包，否則每 5 分鐘疊一個實例

環境變數建議在 `.cmd` 內設好，不要依賴系統 PATH：

```bat
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
cd /d "%~dp0.."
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

```powershell
$env:PYTHONPATH = "src"          # PowerShell 語法（不是 bash 的 PYTHONPATH=src）
.venv\Scripts\python.exe -m pytest tests\ -q
.venv\Scripts\python.exe -m ruff check scripts\ src\
.venv\Scripts\python.exe scripts\monitor_spread.py --once    # 沒有 --check 這個旗標
```

若 `doctor` 或任何 CLI 在輸出時炸 `UnicodeEncodeError: 'cp950'`：

```powershell
$env:PYTHONUTF8 = "1"            # 或永久設定：setx PYTHONUTF8 1
```

> 原因：Windows 主控台預設 cp950，而 CLI 會印 `✅`/`⚠️` 這類字元（`cli.py`、`probe.py`）。
> 這是目前**已知會擋住排程任務**的問題，已在 `docs/architecture/WINDOWS_MIGRATION.md` §3.2 記錄。

**本機實測（2026-12-11，Windows 11 / Python 3.12.14 x64 / pandas 3.1.2 / shioaji 1.8.1）**

| 檢查 | 結果 |
|---|---|
| `pytest -q` | 253 collected → **249 passed / 4 failed**（約 40 秒） |
| `ruff check scripts/ src/` | ✅ All checks passed |
| 4 個失敗 | **全部是缺 `data/` 檔案**（不是程式錯）：<br>`test_basis_monitor` ×2（`data/taifex/front/front_month.csv`）<br>`test_paper_daily_overlay` ×2（`data/taifex/index/TMF_rolladj.csv`） |

> 資料還在共用資料夾、尚未搬進來時，可先跳過這兩個檔確認其餘全綠：
> `pytest --ignore=tests/test_basis_monitor.py --ignore=tests/test_paper_daily_overlay.py -q`

## 已在 Windows 上修掉的問題（2026-12-11）

### R1. `runner.py` 的 PID 存活檢查會殺掉自己

```python
# 舊（Windows 上會出事）
os.kill(pid, 0)
```

Python 在 Windows 把 signal `0` 當成 `CTRL_C_EVENT`（`signal.CTRL_C_EVENT == 0`），
等於對整個 console 群組送出 Ctrl+C。實測結果：`pytest tests/test_runner.py` 直接
`KeyboardInterrupt` 中斷，手動呼叫 `RunnerLock` 也會卡住。

**影響**：舊鎖還在（例如上次當機）時，重啟的交易程式會把自己中斷——正是「最需要它活著」的時候。

**修法**：Windows 分支改用 `OpenProcess` + `GetExitCodeProcess`（不送任何訊號）；
POSIX 分支保留 `os.kill(pid, 0)`，但把 `PermissionError` 視為**存活**（fail-closed，避免誤判死鎖 → 兩個 runner 同時下單）。
新增回歸測試 `tests/test_runner.py::test_pid_alive_self_has_no_side_effect`。

### R2. 資料相依測試在乾淨 clone 上會失敗

`test_basis_monitor.py`、`test_paper_daily_overlay.py` 直接讀 `data/taifex/...`。
`data/` 已改為 gitignored，所以**還沒搬資料前，這 4 個測試一定紅**。
→ 建議之後把它們改成 `pytest.mark.skipif(not path.exists())`，讓「乾淨 clone」也能全綠。

## 注意

- `data/`、`reports/`、`.env` 是 gitignored，不進 repo → 用共用資料夾轉移。
- 富台指即時報價接上後，先「觀察噪音是否減少」，再「重校門檻 2.5/1.5」（見 hard-constraints skill）。
- MDC 帳密需跟永豐期貨「申請 API 權限」，不是開箱即用。
- **`libMDCApi.dll` 是 x64，不是 32 位元**（舊版 `tools/windows_mdc/README.md` 寫錯，已於本文件更正）。
- 這份指南的 7 步是「最小可跑」；完整風險清單（cp950 編碼、OneDrive/SQLite、KILL_SWITCH、runner lock、排程細節）見
  [`docs/architecture/WINDOWS_MIGRATION.md`](architecture/WINDOWS_MIGRATION.md)。

## 本機實測（2026-12-11，Windows 11 / Python 3.12.14 x64）

| 步驟 | 結果 |
|---|---|
| 1. clone / pull | ✅ `bb887b2` |
| 2. venv + `pip install -r requirements.txt` | ✅（見下方註記） |
| 3. `.env` | ⛔ 缺 `SJ_API_KEY`（未提供） |
| 4. 歷史資料 | ⛔ 共用資料夾 `0_Share-MM01` 尚未連線；已用本機備份還原 |
| 5. 排程 | ⛔ 未註冊（等資料與憑證） |
| 6. MDC | ⛔ 缺 host/user/pwd |
| 7. pytest / ruff | 見 `docs/architecture/WINDOWS_MIGRATION.md` §3.4 |

> 註記：若在「沙箱 / 受控環境」建立 venv 時遇到 `ensurepip` 的 `PermissionError`，
> 可先 `python -m venv --without-pip .venv`，再把 base Python 的 `pip` 複製進
> `.venv\Lib\site-packages\`，或改在一般使用者帳號下建立。這是環境限制，不是專案問題。

## 全鏈路驗證（2026-12-15）— 已打通

`monitor_spread.py --once` 在 Windows 跑通整條價差監控：

```
baseline: asof=2026-12-14 mean=1.5887 std=0.0031
TXF 近月 = TXFL6                 ← Shioaji 台指期即時
[20:34:55] TXF=36218 TWN=3074.8 Z=+0.85 → 觀望   ← MDC 富台指即時
```

`reports/sgx/spread_signal.json`：`twn_source="mdc"`、`twn_est=false`（不再估算）。
所需資料已由 `tw-futures-spread-data-2021-2026.tar.gz` 還原（2021–2026 共 6 年）。

### R3. Shioaji 登入在沙箱內需重導 env（`存取被拒 os error 5`）

Shioaji 的 Rust core 會把 token pool 寫到 `%LOCALAPPDATA%`／`%TEMP%`／`%USERPROFILE%`，
這些路徑在 DSH 沙箱（子行程只能寫 workspace）會得到 `存取被拒 (os error 5)`：

```
shioaji.ServerError: login: request token_pool code: 500,
  detail: Failed to create token pool: IO error: 存取被拒。 (os error 5)
```

**解法**：跑 monitor 前把寫檔位置全指到 workspace：

```powershell
$ws = "$env:USERPROFILE\OneDrive\Documents\deepseek-harness\default-workspace\.shioaji_env"
foreach ($s in 'home','tmp','localappdata','appdata') { New-Item -ItemType Directory -Force (Join-Path $ws $s) | Out-Null }
$env:HOME=(Join-Path $ws 'home'); $env:USERPROFILE=(Join-Path $ws 'home')
$env:TMP=(Join-Path $ws 'tmp');   $env:TEMP=(Join-Path $ws 'tmp')
$env:LOCALAPPDATA=(Join-Path $ws 'localappdata'); $env:APPDATA=(Join-Path $ws 'appdata')
```

> 注意：這只影響「DSH 沙箱內」的執行。正式部署（一般使用者帳號、非沙箱）不需要，
> Shioaji 會正常寫 `%LOCALAPPDATA%`。
