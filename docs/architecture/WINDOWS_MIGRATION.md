# macOS → Windows 11 遷移計劃（草案）

> 版本：草案 v0.1（2026-12-10）｜狀態：**只做規劃，尚未修改任何程式碼**
> 依據：讀取本 repo 全部關鍵檔案 + 3 份獨立掃描（src / scripts / docs）+ 在本機 Windows 11 / Python 3.12.14 上的實測
> 標記說明：`✅實測` = 本次在 Windows 機器上實際跑過；`📖讀碼` = 由程式碼閱讀推得，未執行

---

## 0. 結論先講（TL;DR）

1. **比預期好搬**。全 repo 沒有任何 `signal`、`atexit`、`Path.home()`、`expanduser`、`os.system`、`shell=True`、symlink 依賴；所有寫檔都已指定 `encoding="utf-8"`；時間處理用 `ZoneInfo` 且資料層是 tz-aware。真正只有 **1 個 `.py`** 寫死 macOS 絕對路徑（`scripts/chart_live.py:24`）。
2. **真正會擋住的是「環境」而不是「程式」**：`requirements.lock` 內含 macOS 絕對路徑、`bootstrap.sh` 預設 `python3.9` + `../.venv`、缺 `tzdata`/`yfinance`/`requests`、console 是 **cp950**（emoji 直接 `UnicodeEncodeError`）、4 個 launchd plist 沒有 Windows 對應、機器上根本沒有可用的 `python`/`git`/`make`。
3. **搬過去之後有一個實質升級**：目前主力策略（TXF × TWN 價差）卡在「yfinance 富台指日盤凍結 → 日盤監控被關掉、夜盤只能用估算」。Windows 上可跑永豐期貨 **SPF MDC 行情 API**（x64 DLL，`✅實測`），這是 macOS 做不到的；搬遷應順勢把 TWN 報價換掉。
4. **風險最高的是資料，不是程式**：`data/` 約 1 GB 不在 git；`data/journal.sqlite`（28 MB）**不可重建**；而且這份 Windows 拷貝內 **`data/sgx/twn/twn_1min.csv` 主檔不見了，只剩 `.bak_20261203_180859`**（`✅實測`）。

建議分 7 個 Phase、用 4 個 gate 控管；「只搬營運」最快 3 個工作日可上線，「全搬（研究+營運+實盤）」約 8–10 個工作日。

---

## 1. 這套系統現在是什麼

### 1.1 分層（單機模組化單體，無微服務）

```
cli.py / __main__.py            CLI（backtest/paper/live/replay/compare/wf/dashboard/report/...）
  └─ engine/
       ├─ backtest.py           事件驅動回測（下一根 open 成交，避免 lookahead）
       └─ live.py               paper/live 共用事件迴圈（queue + status.json 心跳 + KillSwitch）
            ├─ data/            synthetic | csv | shioaji_feed | replay | aggregator（tick→K 棒）
            ├─ strategy/        純訊號（7 個家族），不決定口數
            ├─ risk/manager.py  進場前檢查 → 口數（風控優先）
            ├─ broker/          paper（本地撮合）| shioaji（限價 IOC 送出）
            ├─ storage.py       SQLite journal（runs/decisions/orders/fills/trades/equity/...）
            └─ notify.py        Telegram
  監控：dashboard.py + web/dashboard.html ← monitoring/snapshot.py（唯讀、只綁 127.0.0.1）
  橫切：execution/kill_switch.py（檔案式急停：專案根目錄出現 KILL_SWITCH）
```

跨行程狀態只有 4 個檔案：`data/journal.sqlite`、`data/status.json`、`data/runner.lock`、`KILL_SWITCH`。

### 1.2 兩種負載（搬遷要分開談）

| 負載 | 內容 | OS 敏感度 |
|---|---|---|
| **A. 營運常駐**（8 支） | `monitor_spread.py`（TXF×TWN 價差監控）、`watchdog.py`、`watchdog_spread.py`、`telegram_bot.py`、`basis_monitor.py`、`realtime_*` ×3 | 高：靠 launchd KeepAlive、靠 CWD、靠本地時區、靠 stdout 編碼 |
| **B. 研究 / 回測**（~86 支） | 純 pandas/numpy 讀 `data/*.csv` | 低：幾乎原樣可跑 |
| **C. 資料抓取**（~39 支） | TAIFEX / TWSE / FinMind / SGX 下載 | 低（urllib/requests、Big5 解碼皆跨平台） |
| **D. 維運 / gate**（~20 支） | `data_steward`、`ops_monitor`、`risk_manager`、`daily_summary`、`validation_suite` | 中：CWD、emoji、排程 |

### 1.3 一個重要背景：主力已經換了

`docs/ARCHIVE_2026-11-29.md` 明載：個股期貨策略（basis / pullback / TMF paper / 每日資料抓取 / paper 營運 / 每週研究）**自 2026-11-29 起封存**，全部改對準：
**台指期（TXF）× 富台指（TWN）跨市場價差套利**，策略研究在另一個 private repo `../taiex-twn-spread`。

但 `config/config.yaml` 仍是舊的個股期貨 demo（mode: backtest、source: synthetic），兩者已經不同步。
→ **搬遷範圍要以「價差監控 + 研究棧」為主，個股期貨那套當遺產程式碼處理。**

### 1.4 現況的資料源鏈路（這是搬遷的真正動機）

| 腳 | 來源 | 狀態 |
|---|---|---|
| 台指期 TXF | Shioaji 即時 bid/ask | 正常 |
| 富台指 TWN | **yfinance 1 分鐘輪詢** | **日盤會凍結 ~15 分鐘** → `session.py:18` 把 `DAY_SESSION_ENABLED=False` 直接關掉日盤監控；夜盤改用「TXF 比例估算」並標 `twn_est` |
| 匯率 USD/TWD | FinMind（台銀即期中價） | 正常 |

`tools/windows_mdc/` 就是為了換掉 yfinance 而留的探路包（永豐期貨 MDC 行情 API，Windows 專用）。**它目前與主系統完全沒有程式連結。**

---

## 2. macOS 上的實際運作方式（要被取代的東西）

### 2.1 安裝（實跑的是這條，不是 README 寫的那條）

```bash
# scripts/bootstrap.sh 的實際行為
PYTHON_BIN=python3.9        # 找不到就 exit 1
VENV_PATH=../.venv          # venv 在 repo 的上一層，不在 repo 內
pip install -r requirements.lock   # 優先吃 lock（含 macOS 絕對路徑！）
pip install -e .
cp .env.example .env && chmod 600 .env
python -m tw_futures project_config ; python -m tw_futures doctor
```

- `Makefile:1`：`PY ?= ../.venv/bin/python`
- `requirements.lock` 末行：`-e /Users/shiuclaire/Documents/.../tw-futures-trader` ← **另一台機器的絕對路徑**
- README 寫 `Python 3.9+（建議 3.11）、macOS / Linux`（**Windows 不在清單內**）

### 2.2 排程（launchd，4 個 job）

| plist | 觸發 | 工作 | 日誌 |
|---|---|---|---|
| `com.twfutures.spread-monitor` | `RunAtLoad` + `KeepAlive` | `monitor_spread.py --daemon`（價差監控） | `data/sgx/monitor.log` |
| `com.twfutures.telegram-bot` | `RunAtLoad` + `KeepAlive` | `telegram_bot.py` | `data/telegram/bot.log` |
| `com.twfutures.watchdog` | `RunAtLoad` + `KeepAlive` | `watchdog.py`（讀 `data/status.json` 心跳） | `data/watchdog.log` |
| `com.twfutures.watchdog-spread` | `StartInterval=300` | `watchdog_spread.py`（一次性檢查後結束） | `data/sgx/watchdog_spread.log` |

四個 plist **都沒有 `EnvironmentVariables`**，只靠 `WorkingDirectory` + Python 端 `load_dotenv(".env")`。
且全 repo **沒有任何 `launchctl` 載入腳本** → 這 4 個 job 一直是手動部署的。

另有 6 個 **DSH Agent 排程**（不在 repo）：Research/Data Steward/Paper/Ops/Risk/Red Team，週一~五 18:00–19:00。其中 5 個在 2026-11-29 已封存（`ARCHIVE_2026-11-29.md:42-46`），文件彼此矛盾，搬遷前要確認。

### 2.3 憑證

`.env`（repo 根目錄，git 已排除）：`SJ_API_KEY`、`SJ_SEC_KEY`、`SJ_CA_PATH`、`SJ_CA_PASSWD`、`ENABLE_LIVE_TRADING`、`TELEGRAM_*`。
`.env.example` **缺 `FINMIND_TOKEN`**（但 `build_asof_universe.py` 等會 `raise SystemExit` 要求它）。
實盤三道鎖：`production: true` + `ENABLE_LIVE_TRADING=true` + `--confirm-live`。

---

## 3. Windows 上會壞掉的東西（含實測）

### 3.1 P0 — 阻斷安裝 / 阻斷啟動

| # | 位置 | 問題 | 證據 |
|---|---|---|---|
| 1 | `requirements.lock` 末行 | `-e /Users/shiuclaire/...` 絕對路徑；`bootstrap.sh:15` 優先吃 lock 且有 `set -e` → **bootstrap 當場中斷** | 📖讀碼 |
| 2 | `requirements.txt` | 缺 **`tzdata`**（Windows 無系統 tz 資料庫）→ `constants.py:24 ZoneInfo("Asia/Taipei")` 可能 `ZoneInfoNotFoundError`；缺 **`yfinance`**（5 支腳本 module-level import）、**`requests`**（`fetch_twn_minute.py`） | 📖讀碼 + ✅實測 `zoneinfo.TZPATH=()` |
| 3 | 機器本身 | 沒有可用的 `python`（只有 Microsoft Store 0-byte 別名）、沒有 `git`、沒有 `make`、沒有 `sqlite3` CLI、沒有 `gh` | ✅實測 |
| 4 | `scripts/bootstrap.sh` | `python3.9`、`../.venv/bin/python`、`chmod 600`、bash heredoc — 全部不存在於 Windows | 📖讀碼 |
| 5 | `Makefile:1,33` | `../.venv/bin/python`、`$$(date +%F)`、`./scripts/*.sh` | 📖讀碼 |
| 6 | 4 個 `*.plist` | launchd 專屬格式 + macOS 絕對路徑 → 不搬就等於**完全沒有排程** | 📖讀碼 |

### 3.2 P1 — 能跑但行為錯誤（最危險）

| # | 位置 | 問題 | 影響 | 證據 |
|---|---|---|---|---|
| 7 | `cli.py`、`probe.py` 多處 `print("⚠️…")`、`print("✅…")` | Windows console 預設 **cp950**，`U+2705/U+274C/U+26A0` 無法編碼 → **`python -m tw_futures doctor` 直接 exit 1**；重導向到檔案更必死 | 排程/服務模式下每個 job 都失敗 | ✅實測（本機 `chcp=950`，PowerShell 顯示中文即亂碼） |
| 8 | `engine/live.py:142` `except KeyboardInterrupt` | Windows 沒有 SIGTERM；關 console / `taskkill` / 服務停止都**不會**變成 KeyboardInterrupt → `finally: _shutdown()`（最後平倉）不執行 | **留倉**（實盤最嚴重） | 📖讀碼 |
| 9 | 全 repo 相對路徑（`"config/config.yaml"`、`"data/journal.sqlite"`、`KILL_SWITCH`、`Path.cwd()`） | Windows 工作排程器/捷徑預設 CWD 是 `C:\Windows\System32` | 找不到設定、log 寫到系統夾、`KILL_SWITCH` 指向錯位置 | 📖讀碼 |
| 10 | `runner.py:30-35` | `os.kill(pid, 0)` 當存活檢查。Windows 上 `0 == signal.CTRL_C_EVENT`（`✅實測`），語意是「對該 process group 送 Ctrl+C」而非 POSIX 的 existence check；且第 32 行把 `PermissionError` 當「已死」→ 可能**兩個 runner 同時下單** | 重複下單 | ✅實測 `CTRL_C_EVENT=0`；活著的 pid 回 True 且未被終止（3.12.14），但屬版本相依行為 |
| 11 | `data/session.py`、`monitor_spread.py:413` | 用 **naive** `datetime.now()` 判斷日夜盤；docstring 自承「以主機本地時間為準」 | 新機時區不是 UTC+8 → 夜盤/日盤整體位移 | 📖讀碼 |
| 12 | `engine/live.py:497-503` | `os.replace(tmp, status.json)`；目標被 dashboard 讀取中時 Windows 會 `PermissionError [WinError 5]`，且只 `log.debug` 吞掉 | dashboard 心跳看起來「掛了」卻無錯誤 | 📖讀碼（Windows 檔案鎖語意） |
| 13 | 整個 repo 位於 **OneDrive 同步資料夾** | SQLite（`journal.sqlite`）+ 每根 K 棒寫 `status.json` + 高頻 CSV，被雲端同步程式取鎖/重寫 | `database is locked`、`disk I/O error`、同步衝突副本 | ✅實測路徑 `C:\Users\User\OneDrive\Documents\...` |
| 14 | `scripts/chart_live.py:24` | `BASE = Path("/Users/shiuclaire/.../tw-futures-trader")` 寫死 | 圖表全 `FileNotFoundError` | 📖讀碼（全 repo 唯一） |
| 15 | 21 支腳本 `sys.path.insert(0, "scripts")` / 10 支 `from trend_ensemble import ...` | 相對 CWD 的 import，換執行方式就 `ImportError` | 研究腳本部分失效 | 📖讀碼 |

### 3.3 P2 — 隱患 / 一致性

- `intel/catalog.py:231` 對「仍開啟中的 SQLite」`unlink()` → Windows `PermissionError`（POSIX 允許）📖
- `runner.py:79`、`kill_switch.py:29` 只 catch `FileNotFoundError`；Windows 檔案被佔用時是 `PermissionError` 📖
- `logger.py:41` `FileHandler` 常駐開檔 → 執行中無法輪替/刪除 📖
- `snapshot.py:123` `sqlite3.connect("file:...?mode=ro", uri=True)` 未編碼路徑；含空白/中文可能出問題（實測一般路徑可用）✅
- `config.py:560` `os.path.expandvars` 在 Windows 會多展開 `%VAR%`；全 repo 無 `expanduser`（`~/x` 不會展開）📖
- `data/*.csv` 讀取多處未指定 `encoding` → 使用者若用 Excel 另存成 Big5/帶 BOM，會 `UnicodeDecodeError` 📖
- `intel/twse.py:136` UA 仍寫 `Macintosh`（無害，但屬殘留）📖
- 全 repo 檔案已是 **CRLF**，缺 `.gitattributes` → 未來 macOS/Windows 混用時 `*.sh` 會 `\r: command not found` 📖

### 3.4 「不用擔心」的部分（避免過度改動）

- 所有寫檔都已 `encoding="utf-8"` + `mkdir(parents=True, exist_ok=True)`
- 檔名時間戳都是 `%Y%m%d_%H%M%S`，**沒有 Windows 禁用字元**
- 時區核心寫法正確（`ZoneInfo` + `tz_localize/astimezone`，沒有手動 +8、沒有 pytz）
- `web/dashboard.html` 用相對 `fetch("/api/...")`，無寫死主機；`dashboard.py:40` 用 `importlib.resources` 載入（打包後仍可讀）
- SQLite 單一寫入者 + `threading.Lock`；讀取端 `mode=ro`、`timeout=2.0`；**沒有開 WAL**（反而避開 Windows 共享記憶體問題）
- Big5 解碼（TAIFEX 契約檔）在 Windows 完全正常，`big5` codec 與 OS 無關
- `sys.executable`（`daily_data_fetch.py:11`）與 `Path(__file__).resolve().parents[1]`（多處）都是正確寫法

---

## 4. 遷移策略：7 個 Phase、4 個 Gate

> 原則：**先讓它「跑得起來、測得過」，再談「跑得久、跑得對」**。每個 Gate 沒過就不進下一階段。

| Phase | 目標 | 主要工作 | Gate（過關條件） | 估時 |
|---|---|---|---|---|
| **P0 決策** | 把不可逆的決定先做掉 | 目標路徑（移出 OneDrive）、Python 版本、搬遷範圍、時區 | 決策表填完 | 0.5d |
| **P1 環境** | 能 import、能跑 pytest | 裝 Python 3.12 x64 + Git；repo 內建 `.venv`；修 requirements（+tzdata/+yfinance/+requests、刪 lock 的 `-e`）；`PYTHONUTF8=1` | **Gate 1**：`pytest -q` 全綠（或與 macOS baseline 同數） | 1d |
| **P2 離線全流程** | 無帳號也能跑完整鏈路 | `backtest --source synthetic`、`replay`、`dashboard`、`report`、`data_steward` | **Gate 2**：replay + dashboard 併跑 1 小時無錯、心跳 age 不持續上升 | 1d |
| **P3 營運常駐** | 取代 4 個 launchd job | 寫 `scripts/win/*.cmd` + `register_tasks.ps1`；`WorkingDirectory`、`ExecutionTimeLimit=PT0S`、`RestartOnFailure` | **Gate 3**：重開機自動起、watchdog 不誤報、kill/重啟循環 3 次正常 | 1.5d |
| **P4 資料還原** | 把 1 GB 歷史搬過來 | 外接硬碟/雲端複製 `data/`；`journal.sqlite` 優先；修復 `twn_1min.csv` | **Gate 4**：`data_steward --asof` CRITICAL=0、`verify_twn_data` PASS、`reproduce.sh` 等值重現 | 1–2d |
| **P5 憑證 / Shioaji** | 能跑 paper | `.env` 重建（含 `FINMIND_TOKEN`）、`icacls` 保護、`.pfx` 路徑、`doctor`、`paper` | 模擬環境跑完一個交易日 | 1d |
| **P6 TWN 報價替換** | 拔掉 yfinance | SPF MDC 橋接（x64 DLL）→ 統一 `QuoteSource` 介面 → 開回日盤監控 | 夜盤 + 日盤都有真實 TWN 報價，且與舊估算比對誤差可解釋 | 2d |
| **P7 實盤硬化** | 上線前防呆 | SIGBREAK 平倉、KILL_SWITCH 絕對路徑、runner lock fail-closed、`windows-latest` CI | 全部 P1 清單歸零 + 一次停電/斷網演練 | 1d |

**最小可用路線（只搬營運）**：P0 → P1 → P3 → P4(部分) → P5 ≈ **3 個工作日**。

---

## 5. 改動清單（依檔案）

### 5.1 一定要改（P0/P1）

| 檔案 | 改動 | 風險 |
|---|---|---|
| `requirements.txt` | 加 `tzdata`、`yfinance`、`requests`（可選 `psutil`） | 低 |
| `requirements.lock` | 刪 `-e /Users/...`（改由 `pip install -e .` 負責）；或整檔重產 | 低 |
| 新增 `requirements.win.txt` 或 `constraints.win.txt` | Windows 專用鎖檔（`pip freeze --exclude-editable`） | 低 |
| `.env.example` | 補 `FINMIND_TOKEN=`；`SJ_CA_PATH` 加 Windows 範例（`C:/certs/Sinopac.pfx`） | 低 |
| `scripts/chart_live.py:24` | `BASE = Path(__file__).resolve().parents[1]` | 低 |
| `cli.py` / `probe.py` / 6 支 scripts | 開頭 `sys.stdout.reconfigure(encoding="utf-8", errors="replace")`，或移除 emoji | 低 |
| 新增 `scripts/win/`（`bootstrap.ps1`、`reproduce.ps1`、`register_tasks.ps1`、`run_daemon.cmd`、`run_once.cmd`） | 取代 3 個 `.sh` + 4 個 plist | 中 |
| 新增 `.gitattributes` | `* text=auto`、`*.sh text eol=lf`、`*.bat eol=crlf` | 低 |

### 5.2 應該改（P1/P2）

| 檔案 | 改動 |
|---|---|
| `runner.py:32` | `PermissionError` → 視為 **alive**（fail-closed）；或改 `psutil.pid_exists` / `OpenProcess+GetExitCodeProcess` |
| `runner.py:79-86`、`kill_switch.py:29` | `except OSError`（含 `PermissionError`） |
| `engine/live.py` | 加 `signal.signal(SIGINT/SIGBREAK, …)`；或文件化「停機一律走 KILL_SWITCH」；`os.replace` 失敗改重試 + `log.warning` |
| `engine/live.py`、`cli.py`、`scripts/*` | 相對路徑 → `ROOT = Path(__file__).resolve().parents[1]` |
| `data/session.py` 呼叫端 | `datetime.now(tz=TAIPEI)` |
| 21 支腳本 `sys.path.insert(0, "scripts")` | 改 `Path(__file__).resolve().parent` |
| `trend_ensemble.py` 等 10 支裸 import | 移進 `src/tw_futures/`（或加 `scripts/__init__.py` 的正規 import） |
| `intel/catalog.py:231` | 先 close 再 unlink，或改用 `os.replace` 原子替換 |
| `config.py:560` | 只展開 `${VAR}`，避免 `%VAR%` 誤傷 |
| `.github/workflows/ci.yml` | 加 `windows-latest` job（用 `requirements.txt`，另外定期驗 lock） |

### 5.3 搬遷後才做（P6）

| 項目 | 內容 |
|---|---|
| TWN 報價抽象 | 目前 `monitor_spread.py` 直接 `import yfinance`；抽出 `QuoteSource`（`yfinance` / `spf_mdc` / `estimate`） |
| SPF MDC 橋接 | 沿用 workspace 既有 `spf-twn`（`twn_quote.py` + 內附 x64 Python 3.12 embeddable），改成輸出 `data/sgx/twn/*.jsonl` 或本機 HTTP |
| 重開日盤 | `session.py:18` `DAY_SESSION_ENABLED=True`（需先確認假訊號消失） |

---

## 6. 準備事項（人 / 機 / 帳號 / 資料）

### 6.1 機器與路徑

- **把 repo 移出 OneDrive**：建議 `C:\trading\tw-futures-trader`（`data/`、`journal.sqlite`、`logs/` 同理）。
  OneDrive 對 SQLite + 每根 K 棒寫檔是地雷（見 §3.2 #13）。
- 時區設 **（UTC+08:00）台北**，並在 Gate 1 用 `tzutil /g` 驗證。
- 電源計畫設「永不睡眠」，關閉自動重開機（Windows Update 活躍時段避開交易時段）。
- **部署拓撲（2026-12-11 確認）**：Windows 只放 **L1 交易核心**；L2 AI 監管與異地心跳留在區網的 Mac mini（已裝 DSH）。
  → 遷移範圍因此縮小：不需要在 Windows 上重建 AI 排程，只要確保 Windows 的 dashboard `/api/*` 可被 Mac mini 讀取（HTTP，**不要** SMB 直讀 SQLite）。
  細節見 [CODE_MAP.md §9](CODE_MAP.md)。

### 6.2 安裝清單

| 項目 | 建議 | 備註 |
|---|---|---|
| Python | **3.12 x64**（`py -3.12`） | `shioaji 1.7.11` 有 `cp37-abi3-win_amd64` wheel ✅；3.13/3.14 應可用但未驗 |
| Git | Git for Windows（附 Git Bash） | 本機目前無 git |
| venv | **repo 內 `.venv`** | 避開 `../.venv` 的跨層搬移問題（與 macOS 慣例不同，需在文件註明） |
| 可選 | `make`（ezwinports）、`gh`、`sqlite3.exe` | 只為沿用 Makefile / release.sh / 查 journal |
| 必備 | VC++ 2010 runtime（`msvcr100.dll`/`msvcp100.dll`） | SPF DLL 已隨附，不必另外裝 |

### 6.3 帳號與憑證（**要重做，不能複製**）

| 項目 | 動作 |
|---|---|
| Shioaji API Key | 若原 Key 綁 macOS 機器/IP 白名單 → 到 API 管理頁加新的對外 IP 或重建 Key（Secret 只顯示一次） |
| Sinopac.pfx（CA） | 從 API 管理頁**重新下載跨平台版**，放 `C:\trading\certs\`，`.env` 寫 `SJ_CA_PATH=C:/trading/certs/Sinopac.pfx` |
| FinMind token | 記進 `.env`（`.env.example` 目前沒有這個欄位） |
| Telegram | `TELEGRAM_BOT_TOKEN` / `CHAT_ID` 可直接沿用 |
| 永豐期貨海期 API | P6 才需要：向營業員要 **行情 host（ip:port）+ 帳密**（與網銀密碼不同） |

> `.env` 權限：`chmod 600` 在 Windows 無效。改用
> `icacls .env /inheritance:r /grant:r "$env:USERNAME:(R,W)"`，並確認 `setup_credentials.py` 加 Windows 分支。

### 6.4 資料搬遷（依「可重建性」分類）

| 資料 | 大小（文件值） | 可重建 | 搬遷優先 |
|---|---|---|---|
| `data/journal.sqlite` | 28 MB | ❌ **不可重建**（稽核紀錄） | **最高** |
| `data/sgx/twn/twn_1min.csv` | 45.9 MB | ✅ 可重抓（`fetch_twn_minute.py`） | 高（**本機目前只剩 `.bak`**） |
| `data/bars/` | 373 MB | ✅ 可重建 | 中 |
| `data/taifex/` | 428 MB | ✅ 可重建 | 中 |
| `data/twse/`、`data/asof/`、`data/finmind*`、`data/market/` | 82 MB×2 + … | ✅ 可重建（有**順序依賴**） | 中 |
| `reports/paper`、`reports/sgx` | 小 | ⚠️ 部分可重建 | 高（歷史紀錄） |
| `.env` | 小 | ❌ 人工重建 | 最高 |
| `data/intraday/`（本機 123 MB） | 123 MB | 部分可重建 | 低（文件未列，這次才出現） |

重建順序（`docs/architecture/MIGRATION.md:105-120`）：
`taifex_download` → `index_futures_continuous` → `taifex_continuous` → `futures_liquidity` → `build_asof_universe` → `asof_leaders` → `finmind_market` → bars。

### 6.5 搬遷前在 macOS 上先做的事（重要）

1. `git status` 確認乾淨、`git push` 最新（含未提交的資料/文件）。
2. 跑一次 `pytest -q` 記下 **baseline 通過數**（Windows 上要對齊這個數字）。
3. 打包 `data/`（建議 7z，注意保留 mtime）+ `reports/` + `journal.sqlite`。
4. 匯出 `.env` 到密碼管理器（**不要**放進壓縮檔一起搬）。
5. 記錄 `launchd` 現況：`launchctl list | grep twfutures`（repo 裡沒有載入腳本，這是唯一能還原的方式）。
6. **確認 `twn_1min.csv` 是否還在 Mac 上**（本機只剩 `.bak`）。

---

## 7. Windows 對應方案（草案，尚未建立）

### 7.1 launchd → 工作排程器

| 原 plist | 建議機制 | 參數 |
|---|---|---|
| `spread-monitor`（常駐） | 排程器 `AtStartup` + `run_daemon.cmd` 迴圈 | `ExecutionTimeLimit=PT0S`、`RestartCount=999`、`MultipleInstances=IgnoreNew` |
| `telegram-bot`（常駐） | 同上 | 同上 |
| `watchdog`（常駐） | 同上 | 同上 |
| `watchdog-spread`（每 5 分） | `schtasks /SC MINUTE /MO 5` 或 `New-ScheduledTaskTrigger -Once -RepetitionInterval`（**不可**用迴圈包裝，它跑完就結束） | `run_once.cmd` |

關鍵：`schtasks` **沒有工作目錄參數** → 一律用 `.cmd` 內 `cd /d "%~dp0..\.."`，或改用 `New-ScheduledTaskAction -WorkingDirectory`。

`run_daemon.cmd` 骨架：

```bat
@echo off
cd /d "%~dp0..\.."
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
set PYTHONUNBUFFERED=1
:loop
  ".venv\Scripts\python.exe" %* 1>>"logs\daemon.out.log" 2>>"logs\daemon.err.log"
  timeout /t 10 /nobreak >nul
goto loop
```

### 7.2 建議目錄

```
C:\trading\
├── tw-futures-trader\        # repo（不在 OneDrive）
│   ├── .venv\                # Windows venv（Scripts\python.exe）
│   ├── .env
│   ├── data\  logs\  reports\
│   └── scripts\win\
│       ├── bootstrap.ps1  reproduce.ps1  release.ps1
│       ├── register_tasks.ps1  unregister_tasks.ps1
│       ├── run_daemon.cmd  run_once.cmd
│       └── README.md
├── certs\Sinopac.pfx
└── spf-twn\                  # SPF MDC 行情橋接（P6）
```

---

## 8. 驗收清單（deterministic checks）

依 `hard-constraints` 原則：**每一項都要 exit 0 才算過**，不要靠「看起來正常」。

```powershell
$PY = "C:\trading\tw-futures-trader\.venv\Scripts\python.exe"
$env:PYTHONUTF8 = "1"

# 1 時區（tzdata 是否生效）
tzutil /g                                  # 必須是 Taipei Standard Time
& $PY -c "from zoneinfo import ZoneInfo; print(ZoneInfo('Asia/Taipei'))"

# 2 依賴完整性
& $PY -c "import pandas,numpy,yaml,dotenv,shioaji,yfinance,requests,tzdata; print('deps ok')"

# 3 單元測試（Gate 1）
& $PY -m pytest -q                          # 通過數 ≥ macOS baseline

# 4 編碼（模擬排程器重導向）
& $PY -m tw_futures doctor > logs\doctor.txt 2> logs\doctor.err   # exit 0、doctor.err 為空

# 5 CWD 無關性（模擬工作排程器）
cd C:\
& $PY C:\trading\tw-futures-trader\scripts\watchdog_spread.py      # 不可 ModuleNotFoundError

# 6 離線全流程（Gate 2）
& $PY -m tw_futures backtest --source synthetic --days 60
& $PY -m tw_futures replay --source synthetic --days 5

# 7 status.json 併發（Gate 2）
#    另一視窗開 dashboard，F5 數次，觀察 /api/status 的 age_seconds 不持續上升

# 8 runner 鎖
& $PY -m tw_futures runner --dry-run        # 連跑兩次：第二次必須被 RunnerLockError 擋下

# 9 SQLite / OneDrive
& $PY -c "import sqlite3;c=sqlite3.connect(r'data/journal.sqlite');print(c.execute('pragma journal_mode').fetchone())"

# 10 排程工作目錄（Gate 3）
Get-ScheduledTask -TaskName "twfutures\*" | % { $_.Actions | Select Execute,Arguments,WorkingDirectory }

# 11 資料健康（Gate 4）
& $PY scripts\data_steward.py --asof (Get-Date -Format yyyy-MM-dd)   # CRITICAL=0
& $PY scripts\verify_twn_data.py --days 10                            # PASS
```

---

## 9. 風險登記簿

| 風險 | 機率 | 影響 | 緩解 |
|---|---|---|---|
| 搬過去才發現 `journal.sqlite` / `twn_1min.csv` 沒帶到 | 中 | 高（稽核斷鏈、監控無基準） | §6.5 先盤點；用 `build_data_manifest.py` 對照 |
| OneDrive 造成 SQLite/檔案鎖 | 中高 | 高 | 移到 `C:\trading`，驗收 #9 |
| cp950 讓排程任務全失敗 | 高 | 中 | `PYTHONUTF8=1` + `reconfigure`，驗收 #4 |
| Windows 停機路徑留倉 | 中 | **極高** | P7 SIGBREAK handler；文件化「停機先建 KILL_SWITCH」 |
| runner lock fail-open → 重複下單 | 低中 | **極高** | `PermissionError` 視為 alive（P1 清單） |
| 排程器 CWD 錯 → 靜默抓不到資料 | 高 | 中 | `.cmd` 內 `cd /d` + 驗收 #5、#10 |
| pandas 版本差異（macOS `2.3.3` vs Windows 若用 3.x） | 中 | 中 | 先釘 `pandas==2.3.3` 對齊 macOS，再另案升級 |
| 搬遷期間 macOS 與 Windows 同時跑 paper → 重複訊號 | 中 | 中 | 明確「單一 writer」切換時點，舊機停用 launchd |
| `SJ_CA_PATH` 反斜線/中文路徑 | 中 | 高（實盤卡關） | 統一路徑格式 + `doctor` 檢查憑證可載入 |
| SPF MDC 主機/帳密申請不到 | 中 | 中 | 保留 yfinance + 估算當 fallback（現況即如此） |

---

## 10. 待決策（需要你拍板）

| # | 問題 | 選項 | 建議 |
|---|---|---|---|
| D1 | 搬遷範圍 | (a) 只搬營運（價差監控）(b) 營運 + 研究棧 (c) 全部含實盤 | **(b)**，實盤另開 gate |
| D2 | 資料怎麼搬 | (a) 外接硬碟 (b) 加密雲端 (c) 全部重抓 | **(a)**，`journal.sqlite` 與 `reports/` 優先 |
| D3 | macOS 是否繼續跑 | (a) 立即切換 (b) 兩地並行 1–2 週（只允許一邊下單） | **(b)**，但 writer 只能一個 |
| D4 | Python / pandas 版本 | 3.12 + pandas 2.3.3（對齊 macOS）／3.12 + pandas 3.x | **先對齊 2.3.3** |
| D5 | TWN 報價要不要這次一起換 | (a) 先搬完、yfinance 照舊 (b) 同時接 SPF MDC | **(b)**，這是搬 Windows 的主要理由 |
| D6 | repo 是否移出 OneDrive | (a) 移出 (b) 留著 | **(a)** |

---

## 11. 下一步（等你確認後才動）

1. 你在 macOS 上跑 §6.5 的盤點，把 baseline 測試數與資料清單貼回來。
2. 我依 D1–D6 的決定，產出 **P1 的實際 patch**（requirements / bootstrap.ps1 / `.cmd` / 路徑修正），一次只動一個 Gate，每步都給可回滾的 diff。
3. Gate 1 過了才碰排程與資料。
