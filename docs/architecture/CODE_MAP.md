# 程式碼對應與精簡（Code Map）

> 版本：v0.1（2026-12-11）｜狀態：**分析文件，未修改程式碼**
> 対象 commit：`df528d7`（= GitHub `main`，`git ls-remote` 已核對一致；本地工作區另有 3 份未提交的 docs）
> 這份文件回答三件事：**① 功能架構對不對得上程式碼 ② 哪些零件可以刪併 ③ 精簡後的樣子**
> 概念層請看 [FUNCTIONAL_ARCHITECTURE.md](FUNCTIONAL_ARCHITECTURE.md)

> **2026-12-18 增量**：下方檔案／行號仍對應歷史基線，不是最新版。新的 PAPER 選約／訊號見 [SPREAD_CONTRACT_POLICY_2026-12-18.md](SPREAD_CONTRACT_POLICY_2026-12-18.md)，看板發布見 [DASHBOARD_MARKET_DATA.md](DASHBOARD_MARKET_DATA.md)，採集與投影見 [READONLY_CAPTURE_V1.md](READONLY_CAPTURE_V1.md)。執行端已加模式、部分成交與未知狀態防護，但成對 LIVE 及持久化重啟對帳未接；見[離線保護與缺口](OPENAI_RED_TEAM_REVIEW_2026-12-18.md)。

> **2026-12-21 增量**（新檔，未在本表行號基線內）：
> - 唯讀採集 adapter：`src/tw_futures/monitor/live_capture.py`（Shioaji TXF bid-ask + MDC TWN/MTWN raw depth → `CaptureSession`）、`tests/test_live_capture.py`。
> - 短窗採集 CLI：`scripts/capture_spread_live.py`（bounded 唯讀、登入→catalog→select→訂閱→observe→乾淨關閉；含 MDC `close()` 逾時守衛）。實測全三檔 1763 筆。
> - MTWN 深度發布器：`spf-twn/mtwn_quote.py`（keep-alive 第 5 程序，寫 `data/sgx/mtwn_depth.json`，解除 `blocked:mtwn_exchange_depth_unavailable`）。
> - 回放引擎：`scripts/replay_multi_leg.py`（走簿成交模型，比較 18 MTWN vs 1 TWN+8 MTWN 的成交率/滑價）。
> - 採集器競態修復：`src/tw_futures/monitor/readonly_capture.py` 的 `ArchiveWriter` 加 `threading.Lock`（修 seq 重複）。
> - 監控健康：`scripts/watchdog_spread.py` 的 `blocked`（缺 MTWN 深度）不再誤報健康檢查，真故障才告警＋寫 `data/sgx/health_snapshot.json`；`scripts/monitor_spread.py` 新增接近門檻預警（\|Z\|>1.6、debounce）。
> - 常駐：監控 venv 已改獨立 Python 3.12；MDC 兩連線可並行；`spf-twn/` 已 git-init（源碼納管、排除密鑰/DLL）。見[採集執行清單](../plan/READONLY_CAPTURE_CHECKLIST_2026-12-21.md)。
> - 訊號統一＋執行腿混合（傍晚）：`executable.py` 的 `evaluate`/`sgx_inputs` 改用 **TXF×TWN**（移除 `pair_baselines.json`，讀 `load_baseline()`）；執行腿 1 TXF:1 TWN+8 MTWN（`QTY`）；`mtwn_quote.py` 改雙根（`twn_depth.json`＋`mtwn_depth.json`）；`chart_live.py` JS 依 `position_ts` 即時標「做空/做多」；`monitor_spread.py` 補 `position_ts`。
> - 委託/成交持久化（B2）：`execution/ledger.py`（唯一真實狀態 SQLite，outbox＋去重＋部位重算＋重啟停送）、`execution/reconcile.py`（啟動對帳三方核對）；測試 `tests/test_ledger.py`、`tests/test_reconcile.py`。

> **2026-12-24 增量**（新檔＋改動，未在本表行號基線內）：
> - 夜盤監控中斷修復：`scripts/watchdog_spread.py` 的 `health_issue` 新增 `evaluation_blocked:<reason>` 告警（evaluation_failed／深度缺檔／baseline 不可用；market_closed 不告警）；`src/tw_futures/monitor/shioaji_quote.py` 新增 `_relogin()`（contracts 查詢失敗重登）；`scripts/run_monitor_autostart.cmd` 改逐程序守衛（缺誰起誰，不再只賭 8791）；`spf-twn/mtwn_quote.py` 的 `publish` 對 PermissionError 重試。事件紀錄 [NIGHT_MONITOR_OUTAGE_2026-12-23.md](../plan/NIGHT_MONITOR_OUTAGE_2026-12-23.md)。
> - 分批平倉（PAPER）：`src/tw_futures/monitor/executable.py` 的 `evaluate` 平倉側改分批（`exec_qty = min(盤面深度, remaining)`、停損輪次至少出 1、三腿全 0 才 blocked）；`scripts/monitor_spread.py` 分批狀態機（`position.json` 加 `remaining`/`rounds_done`；整批一筆 `paper_trades.csv`＋每輪明細 `reports/paper/paper_exit_batches.csv`）。方案 [BATCH_EXIT_PLAN.md](../plan/BATCH_EXIT_PLAN.md)。
> - 保證金更新：`config/spread.yaml` margin 段改官方 2026-12 數字（TX 701,000／TWN US$12,210／MTWN US$1,210）；`src/tw_futures/margin_sizing.py` 預設同步；安全水位 ≈196.9萬（20% 緩衝）。
> - SOR 權益查詢：`scripts/margin_check.py` 新增 `--sor`（QBal 直接查權益，不需簽章）；work_id 總表見 [SOR_SDK_FILES_MAP.md](../plan/SOR_SDK_FILES_MAP.md)、呼叫級規格見 [SOR_API_USAGE_MANUAL.md](../plan/SOR_API_USAGE_MANUAL.md)。
> - 海期簽章 .NET 替代：`spf-twn/sign_helper.cs`→`sign_helper.exe`（CNG 憑證→UTF-16LE→CryptSignMessage→無換行 base64）；`PySorCertHandler.py` 的 LoadCert 失敗自動走 .NET。完整調查 [海期簽章問題紀錄.md](../plan/海期簽章問題紀錄.md)。
> - SDK 文件收錄：`docs/vendor/`（15 份，含 SorAcc.cs 官方語意）。

---

## 0. 結論

| 問題 | 答案 |
|---|---|
| 對得上嗎？ | **檔案層級對得上（90%）**，但**接線對不上**：風控、journal、runner lock、Kill Switch 全部接在「已封存」的引擎管線上，實際在跑的價差監控幾乎沒用到它們 |
| 能更精簡嗎？ | 可以。**10 個功能域 → 5 個**、**8 個常駐/排程 → 6 個**、**6 個通知實作 → 1 個**、**2 條管線 → 1 條**、**2 套部位 → 1 套** |
| 有效率問題嗎？ | 有，但**不是效能問題**（每分鐘輪詢夠用），是**重複實作**與**單一寫入者不成立**的問題 |

---

## 1. 對應總表（功能 → 程式 → 覆蓋度）

> ✅ 完整可用｜🔶 有但接錯線／半套｜⬜ 沒有
> 行號皆對應 `df528d7`。

### 1.1 L1 交易核心

> ⚠️ **判讀提醒（2026-12-17）**：下表「✅/🔶」反映「有沒有這個能力」，但注意**管線 A（個股期貨引擎）已於 2026-11-29 封存**，實際每天在跑的是**管線 B（價差腳本，見 §2）**。凡標「引擎路徑／引擎有」的能力，屬封存的管線 A，價差腳本未必用到。

| 功能 | 程式（檔案:行） | 覆蓋 | 說明 |
|---|---|:---:|---|
| TXF 行情（Shioaji） | `src/tw_futures/data/shioaji_feed.py`、`broker/shioaji.py` | ✅ | 訂閱、kbars、tick callback 都有 |
| TWN 行情（富台指） | `monitor/shioaji_quote.py`（`_fetch_twn`：MDC 優先、yfinance 回退）、`data/sgx_twn.py`（歷史） | ✅ | **MDC 即時（永豐海期 API → `spf-twn/quote.json`）優先**，過期 >60s 才 yfinance 回退；日盤已重開 |
| 匯率 | `data/fx.py:36`（FinMind）、`monitor_spread.py` | ✅ | |
| tick → K 棒 | `data/aggregator.py` | ✅ | 引擎路徑用；腳本路徑直接輪詢 1 分 K |
| 資料品質（串流） | `stream_quality.py` | 🔶 | 只掛在 LiveEngine；腳本沒用 |
| 資料品質（CSV） | `quality_gate.py`、`data/requirements.py` | ✅ | |
| 價差 / Z 指標 | `monitor/signal.py`（`compute_spread`/`decide_signal`） | 🔶 | **已抽成純函數**（2026-12-17，有單元測試），但未進 `strategy/`；回測/live 共用尚未接上 |
| 策略介面 | `strategy/base.py` + 7 家族（`ma_cross`、`mean_reversion`、`pbd`、`market_profile_80`、`opening_range_breakout`、`range_reversal`、`rsi_kd_macd`） | 🔶 | 7 個都在，但**價差策略不在其中** |
| 特徵/指標庫 | `features/*`（atr、bollinger、kd、macd、rsi、opening_range、prior_day、weekly_vp） | ✅ | 同上：引擎路徑用 |
| 風控（口數/保證金/時段/日虧） | `risk/manager.py:102-195` | 🔶 | 完整，但**價差腳本完全沒呼叫** |
| 送單（唯一出口） | `engine/kernel.py:105,158` → `broker/shioaji.py:697` | ✅ | 引擎路徑正確 |
| 第二條送單路徑 | `execution/router.py:7`、`officer.py:30` | ⬜ | **只有測試在用**（`tests/test_execution_boundary.py`），屬冗餘 |
| 成交確認 / 漏回報修復 | `broker/shioaji.py:166`（回報訂閱）、`:207`（`reconcile_orders`）、`:627`（polling） | ✅ | |
| 部位（引擎） | `broker/ledger.py`、`broker/paper.py`、`storage.py` | ✅ | 寫 SQLite |
| 部位（腳本） | `data/sgx/position.json`（`monitor_spread.py` 讀寫） | 🔶 | 第二套部位，與引擎無關 |
| 交易紀錄（引擎） | `storage.py:152`（`TradeJournal`） | ✅ | **沒有任何 script 使用**（已 grep 確認） |
| 交易紀錄（腳本） | `reports/paper/paper_trades.csv`（`monitor_spread.py:110-125`） | 🔶 | 第二套紀錄，CSV append，無 schema 驗證 |
| 帳務對帳 | `engine/live.py:536`（`_reconcile_account`）、`broker/shioaji.py:551`（`margin`）、`:766`（`list_positions`） | 🔶 | 引擎有；腳本沒有 |
| 單一 runner 鎖 | `runner.py:44`（`RunnerLock`） | 🔶 | 引擎有；`monitor_spread.py` **沒有 lock**（可跑兩份） |
| Kill Switch | `execution/kill_switch.py:10`、`engine/live.py:125,365`、`broker/shioaji.py:649-652` | 🔶 | 引擎與下單端有；**腳本不檢查** |
| 心跳狀態 | `engine/live.py:497-503`（原子寫 `status.json`） | ✅ | |
| 訊號狀態 | `reports/sgx/spread_signal.json`（`monitor_spread.py`） | 🔶 | 第二個「狀態檔」 |

### 1.2 L2 AI 監管

| 功能 | 程式 | 覆蓋 | 說明 |
|---|---|:---:|---|
| 執行監督（方向/平倉/停損頻率） | `scripts/supervise_spread.py` | ✅ | 一次性檢查，exit code 當 gate；**但沒有任何排程引用它** |
| 心跳告警 | `scripts/watchdog.py`（`STALE_SEC=120`）、`scripts/watchdog_spread.py` | ✅ | 兩支重疊度高（都讀 json + 發 Telegram） |
| 資料健康 | `scripts/data_steward.py` | ✅ | |
| 營運/風控狀態 | `scripts/ops_monitor.py`、`scripts/risk_manager.py` | ✅ | `risk_manager.py` 是唯一用 `notify.py` 的 script |
| 對帳（live vs 回測） | `scripts/compare_live_backtest.py` | ✅ | |
| 報告（每日摘要） | `scripts/daily_summary.py` | ✅ | 自帶 Telegram 實作（`:93-104`） |
| 視覺化 | `dashboard.py` + `web/dashboard.html`、`chart_spread.py`、`chart_live.py`（`BASE` 寫死 `/Users/...`，`:24`） | 🔶 | 面板非常駐；`chart_live.py` 在 Windows 必壞 |
| 讀取模型 | `monitoring/snapshot.py:110`、`ops/read_model.py:25` | 🔶 | **兩套**（snapshot 直查 SQLite；read_model 產 json） |
| 與人對話 | `scripts/telegram_bot.py`（inbox/outbox jsonl） | ✅ | 但 AI 回覆靠「每 10 分鐘排程」，非事件 |
| 通知 | `notify.py` + 5 支 script 各自實作 | 🔶 | **6 個地方各自呼叫 Telegram API** |
| 維護（測試/靜態檢查） | `tests/`（67 檔）、ruff+mypy 設定、`scripts/validation_suite.py`、`execution_check.py`、`config_check.py` | ✅ | CI 只有 ubuntu |
| 研究 | `engine/backtest.py`、`walkforward.py`、`multi_walkforward.py`、`research/*`、`scripts/research_*.py` | ✅ | 164 支腳本大部分是一次性分析 |

### 1.3 L3 人

| 功能 | 程式 | 覆蓋 | 說明 |
|---|---|:---:|---|
| 三道實盤鎖 | `config.py:352-358`（驗證）、`cli.py:256-264` | ✅ | production / simulation 互斥 + `ENABLE_LIVE_TRADING` |
| 參數設定 | `config/*.yaml`（9 檔） | 🔶 | 價差策略參數**不在 yaml**，寫死在 `monitor_spread.py` |
| 急停 | `KILL_SWITCH` 檔案 | 🔶 | 引擎有效、腳本無效 |
| 排程 | `scripts/*.plist`（4 個）、DSH agent（6 個，不在 repo） | 🔶 | 全部 macOS/外部，Windows 無對應 |

### 1.4 覆蓋度小結

| 層 | ✅ | 🔶 | ⬜ | 判讀 |
|---|:---:|:---:|:---:|---|
| L1 | 9 | 12 | 1 | 零件齊，但**兩套並存** |
| L2 | 8 | 5 | 0 | 零件齊，**缺編排** |
| L3 | 1 | 3 | 0 | 鎖有效，**參數與排程外掛** |

**一句話**：**功能覆蓋率很高，整合度很低。** 問題不是「缺什麼」，是「同一件事有兩個版本，而且只有一個版本在跑」。

---

## 2. 核心發現：兩條互不相通的管線

```mermaid
flowchart LR
    subgraph PA["管線 A：引擎（個股期貨，2026-11-29 封存）"]
        A1["CLI<br/>python -m tw_futures"]
        A2["LiveEngine / BacktestEngine"]
        A3["RiskManager"]
        A4["ExecutionKernel（唯一送單出口）"]
        A5["ShioajiBroker / PaperBroker"]
        A6["TradeJournal（SQLite）"]
        A7["data/status.json"]
        A1 --> A2 --> A3 --> A4 --> A5
        A4 --> A6
        A2 --> A7
    end

    subgraph PB["管線 B：腳本（TXF×TWN 價差，目前主力）"]
        B1["monitor_spread.py --daemon"]
        B2["QuoteSource<br/>Shioaji(TXF)+MDC(TWN)+FinMind(FX)"]
        B3["monitor/signal.py<br/>compute_spread / decide_signal"]
        B4["reports/sgx/spread_signal.json"]
        B5["data/sgx/position.json"]
        B6["reports/paper/paper_trades.csv"]
        B2 --> B1 --> B3
        B1 --> B4
        B1 --> B5
        B1 --> B6
    end

    subgraph CON["共用（只讀）"]
        C1["dashboard.py"]
        C2["watchdog_spread.py"]
        C3["supervise_spread.py"]
        C4["Telegram（6 個實作）"]
    end

    A6 --> C1
    A7 --> C1
    B4 --> C1
    B4 --> C2
    B4 --> C3
    A7 --> C4
    B4 --> C4
```

| 能力 | 管線 A（引擎） | 管線 B（腳本，實際在用） |
|---|---|---|
| 風控閘門 | `RiskManager` | ❌ 只有腳本常數（`ENTRY_Z`/`STOP_PCT`） |
| 交易紀錄 | SQLite journal（可稽核） | CSV append |
| 部位狀態 | ledger + SQLite | `position.json` |
| 單一 runner | `RunnerLock` | ❌ 無 |
| Kill Switch | ✅ | ❌ |
| 帳務對帳 | `_reconcile_account` | ❌ |
| 回測一致性 | 同一 `Strategy` 介面 | ❌ 重寫一份 Z 計算 |

> **這就是「架構對不對得上」的真正答案**：圖上畫的（風控→kernel→journal→dashboard）是管線 A，但**每天在跑的是管線 B**。兩者只共用「檔案」與「通知」，不共用「程式」。

**風險排序**（以「已接真單」為前提）：
1. 沒有 Kill Switch 與 runner lock → 緊急停不掉、可跑兩份。
2. 沒有風控與對帳 → 口數、保證金、margin call 全靠人看。
3. 沒有 journal → 事後無法回答「為什麼進場、成交價合理嗎」。

---

## 3. 精簡方案（10 → 5）

### 3.1 目標架構

```mermaid
flowchart TB
    subgraph SRC["① 行情（可替換來源）"]
        Q1["Shioaji · TXF"]
        Q2["SPF MDC · TWN"]
        Q3["FinMind · FX"]
    end

    subgraph CORE["② 交易核心（單一 runtime、單一 writer）"]
        R1["QuoteSource 介面"]
        R2["正規化 + 品質"]
        R3["Strategy（價差 Z）"]
        R4["RiskManager"]
        R5["ExecutionKernel"]
        R6["Broker"]
        R7["Journal（唯一真相）"]
        R8["status.json（即時快照）"]
    end

    subgraph OBS["③ 觀測（單一出口）"]
        O1["Alerts S0–S3"]
        O2["Snapshot / Read Model"]
        O3["Dashboard + K 線"]
    end

    subgraph GOV["④ 治理"]
        G1["研究 / 回測 / WF"]
        G2["參數集版本化"]
        G3["測試 / CI / 分層檢查"]
    end

    subgraph OPS["⑤ 營運"]
        P1["排程器（2 常駐 + 4 定時）"]
        P2["憑證 / 備份"]
        P3["AI 監管（讀 O2/O1）"]
    end

    Q1 --> R1
    Q2 --> R1
    Q3 --> R1
    R1 --> R2 --> R3 --> R4 --> R5 --> R6 --> R7 --> R8
    R7 --> O2
    R8 --> O1
    O2 --> O3
    O1 --> P3
    O3 --> P3
    G1 --> G2 --> R3
    G3 --> CORE
    P1 --> CORE
```

**五個功能域，一個 runtime**：
`① 行情 → ② 核心（策略+風控+執行+journal）→ ③ 觀測 → ⑤ 營運`，`④ 治理`橫切。
跟原架構的差別：**不再有「引擎 vs 腳本」的雙軌**，價差策略變成 `strategy/` 裡的一個實作，行情變成 `QuoteSource` 的一個 adapter。

### 3.2 刪併表（依 ROI 排序）

| # | 動作 | 對象 | 省下什麼 | 風險 | 順序 |
|---|---|---|---|---|---|
| S1 | **移除第二條送單路徑** | `execution/router.py`、`officer.py`（只被測試用） | 1 個混淆來源；H1 可變成真約束 | 低（改測試） | 1 |
| S2 | **部位單一化** | `position.json` → 由 journal 推導 | 重啟不一致風險 | 中（需遷移腳本） | 2 |
| S3 | **通知單一化** | 6 處 Telegram → `alerts.py`（S0–S3、去重、SLA） | 5 份重複重試/格式化邏輯 | 低 | 2 |
| S4 | **監控常駐單一化** | `monitor_spread` + `watchdog` + `watchdog_spread` → `core daemon` + `health check` | 3 個進程 → 2 個 | 中 | 3 |
| S5 | **狀態檔收斂** | `status.json` / `spread_signal.json` / `position.json` / `paper_state.json` → `journal` + `status.json` | 4 個狀態檔 → 2 個 | 中 | 3 |
| S6 | **價差策略抽進 `strategy/`** | `monitor_spread.py` 的 Z 邏輯 | 回測/live 共用一份程式（目前兩份） | 中（要對齊回測） | 4 |
| S7 | **行情抽 `QuoteSource`** | yfinance / SPF / Shioaji | 換源不動策略；日盤可開 | 中 | 4 |
| S8 | **研究腳本歸檔** | 164 支 → 12 個入口 + `archive/` | 認知負擔；clone 後的搜尋噪音 | 低（搬檔案） | 5 |
| S9 | **讀取模型單一化** | `snapshot.py` 與 `read_model.py` | 2 套查詢邏輯 | 低 | 5 |
| S10 | **排程收斂** | 4 plist + 6 DSH agent → 2 常駐 + 4 定時 + 1 AI | 維護點減半 | 低 | 6 |

> **進度更新（2026-12-17）**：
> - **S7 已完成**：行情抽 `QuoteSource`（`monitor/quote_source.py` 的 `make_quote_source()` + `ShioajiMdcQuoteSource`）。
> - **S6 部分完成**：Z 邏輯已抽到 `monitor/signal.py` 的 `compute_spread()`／`decide_signal()`（純函數 + 單元測試），但**尚未進 `strategy/`**，回測/live 的 parity 對齊未驗證。
> - **另新增（能力不存在才新寫）**：`broker/factory.py` 的 `make_broker()`（交易層永豐/凱基二選一）+ `config/config.yaml` 的 `broker:` 欄位。
> - `monitor_spread.py` 已改用「`make_quote_source` + `compute_spread`/`decide_signal`」三層脫鉤，換券商=寫 `KgiQuoteSource`/`KgiBroker` + config 改兩行。

### 3.3 不要做的事（避免過度重構）

| 誘惑 | 為什麼不做 |
|---|---|
| 把 `LiveEngine` 與 `BacktestEngine` 合併成一個巨大引擎 | 兩者共享 `ExecutionKernel` 已足夠；硬合併會把回測的「同步、無網路」特性弄髒 |
| 把 SQLite 換成 PostgreSQL / 加 Redis | 單機、每日數千筆；換來的是維運負擔，不是效能 |
| 把 dashboard 改成 SPA + 前端框架 | 現在是原生 HTML/JS + 標準庫，零依賴；改了就多一條供應鏈 |
| 用 LLM 取代風控或下單判斷 | 破壞可重放與可稽核（P1/P5） |
| 把所有 164 支腳本改寫成套件 | 一次性研究腳本沒有維護價值；歸檔比重構便宜 |

### 3.4 精簡後的規模對照

| 指標 | 現在 | 精簡後 | 說明 |
|---|---:|---:|---|
| 功能域 | 10 | 5 | 見 §3.1 |
| 交易管線 | 2 | 1 | 引擎接管價差策略 |
| 送單路徑 | 2 | 1 | S1 |
| 部位來源 | 2 | 1 | S2 |
| 狀態/紀錄檔 | 8 | 2（journal + status） | S5 |
| 通知實作 | 6 | 1 | S3 |
| 常駐進程 | 3（monitor + 2 watchdog） | 2（core + health） | S4 |
| 排程項目 | 10（4 plist + 6 agent） | 7（2 常駐 + 4 定時 + 1 AI） | S10 |
| 研究入口腳本 | ~86 支 | 12 支 + archive | S8 |

---

## 4. 效率：真正的瓶頸在哪

| 面向 | 現況 | 有問題嗎 | 建議 |
|---|---|---|---|
| **延遲**（tick → 決策） | 每分鐘輪詢（`monitor_spread` sleep/loop） | 對 5 分鐘級策略**夠用**；對 tick 級停損**不夠** | 停損用 tick callback（引擎已有），訊號維持分鐘級 |
| **進程數** | 3 常駐 + 4 排程 | 中：每個都在讀同一批檔案 | 收斂到 2 常駐 |
| **IO** | 每分鐘寫 CSV + json；dashboard 每 3 秒讀 | 低 | 維持 |
| **重複計算** | 腳本與回測各算一次 Z | 中：兩份邏輯會漂移 | S6 |
| **啟動時間** | `python -m tw_futures` 需 import pandas/shioaji | 低（一次性） | — |
| **失敗模式** | 無 lock、無 kill switch（腳本路徑） | **高** | S2/S4 |
| **可觀測性** | 20 個檔案碰狀態檔 | 中 | S9：統一 SnapshotRepository |

> **結論**：這套系統的瓶頸不是 CPU 或網路，是**「同一件事有兩份實作，且只有一份有防護」**。精簡的主要收益是**降低事故率**，不是加快速度。

---

## 5. 檔案級資料流（誰寫、誰讀）

```mermaid
flowchart LR
    subgraph W["寫入者（必須唯一）"]
        W1["交易核心<br/>（引擎）"]
        W2["monitor_spread.py"]
        W3["排程腳本<br/>（摘要/對帳/K線）"]
    end
    subgraph F["狀態與紀錄"]
        F1["journal.sqlite<br/>（append-only）"]
        F2["status.json<br/>（原子覆寫）"]
        F3["signal.json / position.json"]
        F4["reports/paper/*.csv"]
        F5["reports/**/*.md,json"]
    end
    subgraph RD["讀取者（唯讀）"]
        R1["dashboard"]
        R2["watchdog / supervise"]
        R3["AI 監管"]
        R4["人（瀏覽器/Telegram）"]
    end

    W1 -->|"唯一寫"| F1
    W1 -->|"唯一寫"| F2
    W2 -->|"唯一寫（目前）"| F3
    W2 -->|"唯一寫"| F4
    W3 -->|"唯一寫"| F5

    F1 --> R1
    F2 --> R1
    F3 --> R1
    F3 --> R2
    F1 --> R3
    F3 --> R3
    F5 --> R3
    R1 --> R4
    R3 --> R4
```

**單一 writer 規則（現況 vs 目標）**

| 檔案 | 現在的 writer | 目標 writer | 備註 |
|---|---|---|---|
| `data/journal.sqlite` | 引擎（唯一） | 交易核心 | ✅ 已符合 |
| `data/status.json` | 引擎 | 交易核心 | ✅ |
| `reports/sgx/spread_signal.json` | `monitor_spread.py` | 交易核心 | 🔶 併入 status |
| `data/sgx/position.json` | `monitor_spread.py` | 交易核心（由 journal 推導） | 🔶 取消 |
| `reports/paper/paper_trades.csv` | `monitor_spread.py` | journal（CSV 只做匯出） | 🔶 |
| `reports/**` | 多支排程腳本 | 各腳本唯一 | ✅ 檔名不重疊 |

---

## 6. 執行時序（程序／排程視圖）

```mermaid
sequenceDiagram
    autonumber
    participant OS as 排程器（工作排程器/systemd）
    participant Core as 交易核心（常駐）
    participant Quote as 行情來源
    participant Broker as 券商
    participant FS as journal / status
    participant AI as AI 監管（定時）
    participant Human as 人

    OS->>Core: 開機啟動（RunnerLock）
    Core->>Quote: 登入 + 訂閱 TXF/TWN/FX
    Quote-->>Core: tick / 1 分 K
    Core->>FS: 寫 status.json（心跳）
    OS->>AI: 每 5 分鐘 / WATCH_ON 事件
    AI->>FS: 讀 status / signal
    AI->>Human: 只在異常時 S0/S1
    Core->>Broker: 訊號成立 → 送單
    Broker-->>Core: 成交回報
    Core->>FS: order / fill / trade
    Note over Core: 13:45 收盤前強制平倉
    OS->>Core: 收盤後重啟（對帳）
    Core->>Broker: list_positions / margin
    Core->>FS: reconcile 結果
```

---

## 7. 建議執行順序（接續 FUNCTIONAL §11）

| 步驟 | 動作 | 為什麼先做 | 驗收 |
|---|---|---|---|
| 1 | S1 刪第二條送單路徑 + H1 檢查 | 5 分鐘的事，卻能永久鎖住「繞過風控」的路 | `check_layering` 綠燈 |
| 2 | S3 通知單一化 | 讓後面的告警可被信任 | 6→1，S0 去重有效 |
| 3 | S2/S5 部位與狀態單一化 | 讓「重啟」變成安全操作 | 重啟後對帳一致 |
| 4 | S6/S7 策略與行情抽介面 | 讓回測與 live 用同一份程式 | 同參數回測與 paper 一致 |
| 5 | S4/S10 進程與排程收斂 | 降低 Windows 上的維運點 | 2 常駐 + 4 定時 |
| 6 | S8 腳本歸檔 | 降低認知負擔 | 入口 ≤ 12 支 |

> 這 6 步與 Windows 遷移的 P1→P5 是同一條路：**精簡做完，遷移會變簡單**（要搬的東西更少、要驗的介面更少）。
>
> **決策已定（2026-12-11）：走 (a) 以引擎為主幹。** 因此 S6/S7 的實作方式改為「把價差策略搬進 `Strategy` 介面 + 新增 `QuoteSource`」，細節與前置決策見 §8。

---

## 8. 以引擎為主幹：實作路徑

### 8.1 為什麼是引擎

| 引擎已有的 | 腳本要自己重做的 |
|---|---|
| `RiskManager`（口數／保證金／時段／日虧／margin call） | 手寫常數 |
| `ExecutionKernel`（單一送單出口、風控必經） | 直接呼叫 broker |
| `TradeJournal`（SQLite，可稽核） | CSV append |
| `RunnerLock`、`KILL_SWITCH`、`RECONCILING` | 無 |
| `BacktestEngine` 與 `LiveEngine` 共用策略介面 | 回測與 live 兩份程式 |

把價差策略搬進來，等於**用 300 行引擎換掉 400 行腳本 + 補回 5 個缺的能力**。

### 8.2 第一個難題：價差是「兩腿商品」，引擎是「單商品」

`ExecutionKernel.execute_signal()`、`RiskManager.screen_entry()`、`Position` 全部以**單一 `symbol`** 為單位（`kernel.py:60-136`）。但價差是 **TXF 與 TWN 兩腿同時存在**，而且兩腿在**不同交易所、不同券商、不同幣別**。

```mermaid
sequenceDiagram
    autonumber
    participant K as ExecutionKernel
    participant SB as SpreadBroker（新）
    participant A as 券商 A · TXF
    participant B as 券商 B · TWN
    participant J as Journal

    K->>SB: place_market_order(SpreadSpec, side, qty)
    SB->>A: 腿 1：TXF 限價 IOC
    A-->>SB: 成交（或拒單）
    alt 腿 1 成交
        SB->>B: 腿 2：TWN 限價 IOC
        alt 腿 2 成交
            B-->>SB: 成交
            SB->>J: 記 spread_order（兩腿皆成交）
            SB-->>K: Fill（合成價差價）
        else 腿 2 失敗
            B-->>SB: 拒單 / 逾時
            SB->>A: 回沖腿 1（反向平掉）
            A-->>SB: 回沖結果
            SB->>J: LEGGING_FAILURE（單腿裸露 → 已回沖）
            SB-->>K: raise（本輪不成交）
        end
    else 腿 1 失敗
        A-->>SB: 拒單 / 逾時
        SB->>J: 記「未成交」
        SB-->>K: raise（未裸露）
    end
```

**Legging 政策（必須先定，不能事後補）**：

| 情況 | 動作 | 記錄 | 通知 |
|---|---|---|---|
| 腿 1 失敗 | 不送腿 2 | `spread_order: rejected` | S1 |
| 腿 1 成交、腿 2 成交 | 正常部位 | `spread_order: filled` | S1 |
| 腿 1 成交、腿 2 失敗 | **立即回沖腿 1**（限價 IOC ×2 次） | `LEGGING_FAILURE` | S0 |
| 回沖也失敗 | 停止該策略 + 人工介入（但不影響其他策略） | `NAKED_LEG` | **S0 最高** |
| 腿 2 只部分成交 | 接受部分（按最小口數），剩餘回沖 | `partial_spread` | S1 |

### 8.3 商品與比例：已定案 1 TXF : 18 MTWN

**2026-12-11 確認**：交易的價差單位是 **1 口 TXF 對 18 口 MTWN**（Micro FTSE Taiwan Index Futures），回測已完成。

名目換算（TWN = US$40/點〔SPF 文件〕；MTWN 規格未查證，由你的 18 口反推 ≈ US$4/點；FX ≈ 31.4、TXF 200 TWD/點）：

```
1 TXF 名目   ≈ 23,150 × 200          = NT$4.63M
1 MTWN 名目  ≈ 1,900 × 4 × 31.4      = NT$0.239M
1 TXF ≈ 19.4 MTWN（純名目）
用 18 口     → 名目覆蓋 93%，殘 7% 淨暴露
```

> 18 而不是 19.4，若來自 beta／迴歸調整而非名目，**請記進參數集**（否則半年後沒人知道 18 怎麼來的）。

#### 損益空間：不能用單一乘數

引擎的 `ContractSpec.pnl(entry, exit, qty)` 假設「一個價格 × 一個乘數」。1:18 的兩腿在**不同指數、不同幣別**，沒有單一乘數可以表達。可行做法是把部位報價成「以 TXF 點為單位的合成價」：

```
syn = TXF − (18 × 4 × FX / 200) × MTWN
    = TXF − 11.30 × MTWN            （FX ≈ 31.4 時）

1 點 syn  = NT$200
1 點 MTWN → syn −11.30 點 → −NT$2,260
1 點 TXF  → syn +1.00 點 → +NT$200
```

這個定義讓 `SpreadSpec.multiplier = 200`、`tick` 與停損都還能用引擎既有的語意，同時損益與實體部位一致。

#### 訊號空間 vs 損益空間（**已確認：回測用 s**）

現行策略用 **log 比值**：`s = ln(TXF) − ln(MTWN) − 0.25 × ln(FX)`（`monitor_spread.py:55`）。
`backtest_5min_spread.py:94-105` 的損益是 `Δs − cost`，`-3%` 停損也是套在 `Δs` 上（`spread` 是 log 值）。所以：

| 項目 | 策略的 s | 實體部位 |
|---|---|---|
| 價格空間 | 對數比值（無單位，輸出當 bp 用） | TWD（線性） |
| FX 權重 | **0.25** | **1.00**（18 口 MTWN 全是 USD） |
| 名目覆蓋 | 假設 1:1 | 18/19.4 = **93%** |
| 停損 -3% | 套在 s 上 ✅ | — |

**結論**：回測與監控自洽，但**與實際 18 口部位的報酬率不是同一個數**。差異 ≈ `(1−0.93)×Δln(TXF) + 0.75×Δln(FX)`，年化追蹤誤差約 3–4%。

| # | 決策 | 建議 |
|---|---|---|
| **D0-e** | 要不要保留「s 當報酬」？ | **保留 s 當訊號空間，但另加 TWD 換算層**（回測報告與 paper 對照都用換算後的 TWD），不要把兩者混用 |
| **D0-f** | 停損掛在哪個空間 | 策略出場用 s（回歸）；風控硬停損用換算後 TWD %；兩者用歷史資料比對差異 |

**仍待決的一題**

| # | 問題 | 選項 | 影響 |
|---|---|---|---|
| D0-f | 停損用「s 回歸」還是「TWD -3%」？ | (i) 只用 s (ii) 只用 TWD (iii) 兩者都掛（先到先觸發） | 決定 `stop_distance` 的語意與回測一致性 |

### 8.4 設計：合成商品 + 腿執行器

```
            ┌──────────────────────────────────────────────┐
            │ ExecutionKernel / RiskManager（不改介面）      │
            └───────────────┬──────────────────────────────┘
                            │ 把它當成一個「商品」
            ┌───────────────▼──────────────────────────────┐
            │ SpreadSpec（duck-type: 借 ContractSpec 介面）  │
            │  underlying="TXF-MTWN"  multiplier=200        │
            │  syn = TXF − 11.30 × MTWN（FX 動態）           │
            │  tick_for() / round_price() / initial_margin() │
            │  pnl() → 兩腿實算（覆寫，不用單一乘數）          │
            └───────────────┬──────────────────────────────┘
                            │
            ┌───────────────▼──────────────────────────────┐
            │ SpreadBroker（新）                            │
            │  place_market_order() → 1 TXF + 18 MTWN        │
            │  + legging 回沖 + 兩腿部位紀錄                  │
            └───────┬───────────────────────┬──────────────┘
                    │                       │
              ShioajiBroker(TXF)      MtwnBroker(SPF 或 paper)
```

要點：

1. **不改 kernel 簽名**：`SpreadSpec` 只要提供 kernel/risk 用到的那 9 個方法（duck typing），就能直接餵進去。
2. **`SpreadBroker` 是唯一知道「兩腿」的地方**：kernel 仍然以為自己在交易一個商品（口數單位 = 1 TXF + 18 MTWN）。
3. **回測同一條路**：`SpreadSpec` + 合成 bar（兩腿對齊後的 syn 序列）→ `BacktestEngine` 直接跑；paper 用 `PaperSpreadBroker`（兩腿都模擬）。
4. **風控自動生效**：口數、保證金、時段、日虧、margin call 全部沿用，不用重寫。
5. **損益以兩腿實算為準**（D0-e）：`SpreadSpec.pnl()` 覆寫成「TXF 腿 + MTWN 腿 + 匯兌」三段相加，避免用單一乘數近似。

### 8.5 遷移步驟（每一步都能獨立驗收）

| 步驟 | 做什麼 | 檔案 | 驗收 |
|---|---|---|---|
| **M1** | 定義 `SpreadSpec` + 價差 Bar 合成（DailyBar from legs） | 新增 `src/tw_futures/contracts.py`（擴充）或 `spread.py` | 用歷史資料算出與 `monitor_spread` 相同的 Z |
| **M2** | `SpreadStrategy`（把 Z 邏輯搬進 `Strategy` 介面） | 新增 `strategy/spread_zscore.py` | `BacktestEngine` 跑出與現有回測一致的績效（誤差 < 1%） |
| **M3** | `QuoteSource` 抽象 + TWN adapter（先 paper/CSV，可換 SPF） | 新增 `data/quotes.py` | 換源不改策略程式 |
| **M4** | `PaperSpreadBroker`（兩腿模擬 + legging 邏輯） | 新增 `broker/spread_paper.py` | 注入「腿2 失敗」測試 → 回沖被執行 |
| **M5** | `SpreadBroker`（真實兩腿；TXF via Shioaji、TWN via 可替換 broker） | 新增 `broker/spread_live.py` | 模擬環境單腿/雙腿/拒單/逾時全部走過 |
| **M6** | 排程切換：`monitor_spread` 退役，改由 `python -m tw_futures live` 跑價差 | `config/spread.yaml` | paper 一週，訊號與舊腳本一致 |
| **M7** | AI 監看改讀 journal + status（不再讀 `signal.json`） | `alerts.py`、`agent` | AI 監看得開率 100%、無重複通知 |

> **M1–M7 進度（2026-12-17）**：
> - ✅ **M3 完成**：`QuoteSource` 抽象（`monitor/quote_source.py` + `ShioajiMdcQuoteSource`）。
> - 🔶 **M5 部分**：`SpreadBroker`（兩腿＋legging）已寫（`broker/spread_broker.py`，有單元測試），未接 live、無 `SpreadSpec`。
> - 🔶 **M2 部分**：價差 Z 邏輯已抽到 `monitor/signal.py`（純函數），未進 `strategy/`。
> - ⬜ **M1/M4/M6/M7 未做**：`SpreadSpec`、`PaperSpreadBroker`、排程切換、AI 改讀 journal。

### 8.6 需要的測試（先寫，再實作）

| 測試 | 內容 | 為什麼 |
|---|---|---|
| `test_spread_spec` | 乘數、tick、保證金、pnl 對照手算 | 避免「價差單位」定義漂移 |
| `test_legging_rollback` | 腿 2 失敗 → 腿 1 被回沖 | 這是唯一會裸露風險的路徑 |
| `test_legging_double_fail` | 回沖也失敗 → HALT + S0 | 最壞情境 |
| `test_spread_backtest_parity` | 新舊回測績效一致 | 搬家不能改變策略行為 |
| `test_spread_risk_sizing` | 1:1 與 n:1 的口數計算 | 風控正確性 |
| `test_quote_source_swap` | 換行情源不影響訊號 | 可替換性 |

### 8.7 與無人值守的關係

搬進引擎後，§13 的預設動作才「有地方掛」：

| 無人值守需求（FUNCTIONAL §13） | 引擎對應 |
|---|---|
| 開盤前自檢 | `cli.py doctor` + 啟動檢查（需補 `--preflight`） |
| 斷線平倉 | `LiveEngine` 的 stream quality → `_emergency_stop` |
| 對帳後才准交易 | `RECONCILING`（需補 `list_positions` 比對與自動恢復） |
| crash loop 上限 | 排程器 + `RunnerLock`（需補重啟計數） |
| 異地心跳 | **不存在**，需新增 dead-man switch（`alerts.py` 定時心跳） |
| AI 棘輪 | **不存在**，需新增 `ai_hold` 讀取（kernel 進場前檢查一次） |

---

## 9. 部署視圖：兩台機器（已在你的網域內）

> **現況（2026-12-17）**：目前是**單機 Windows** 跑監控，富台指已改接本機 **MDC 即時報價**（`spf-twn/quote.json`），不再是「MTWN API 待辦」。下面「兩台機器」是**未來無人值守的目標部署**，尚未實作。

你說網域內另有一台 **Mac mini 裝了 DSH**，MTWN 即時 API 待辦中。那正好把「無人值守」缺的兩個角色補上：

```mermaid
flowchart TB
    subgraph W["Windows 主機 · L1 交易核心"]
        C1["tw_futures live<br/>（常駐、唯一 writer）"]
        C2["journal.sqlite / status.json"]
        C3["dashboard 127.0.0.1:8787"]
        C4["SPF MDC 橋接<br/>（MTWN 即時，待 API）"]
    end

    subgraph M["Mac mini · L2 AI 監管 + 異地心跳"]
        A1["DSH agents<br/>監看 / 對帳 / 報告"]
        A2["心跳監看<br/>Windows 停了會知道"]
        A3["Telegram bot<br/>（雙向）"]
    end

    subgraph X["外部"]
        B1["券商 A · TXF"]
        B2["券商 B · MTWN"]
        T["Telegram"]
        N["NTP"]
    end

    C1 -->|"委託"| B1
    C1 -->|"委託"| B2
    C1 -->|"寫入"| C2
    C1 -->|"每 15 分鐘心跳"| A2
    C2 -->|"HTTP 唯讀 API"| A1
    A1 -->|"S0–S3"| A3
    A2 -->|"同機"| A3
    A3 -->|"推播"| T
    C3 -->|"區網瀏覽器"| M
    W -.->|"時鐘同步"| N
    M -.->|"時鐘同步"| N
```

### 9.1 通訊契約（跨機器）

| 方向 | 協定 | 內容 | 頻率 | 失敗時 |
|---|---|---|---|---|
| Windows → Mac mini | HTTP `GET /api/status`（dashboard 既有） | 心跳、部位、Z、品質 | 每 60s | Mac mini 視為「無消息」，連續 3 次 → S0 |
| Windows → Mac mini | HTTP `GET /api/runs`、`/api/run` | 交易日誌摘要 | 每 5 分鐘 | 重試 2 次 |
| Mac mini → Windows | 檔案 `ai_hold.json`（單向、只能收緊） | 禁新倉 | 事件 | 檔案過期即忽略 |
| 兩邊 | NTP | 時間同步 | 系統預設 | 時間偏移 > 5s → 告警 |

### 9.2 三條硬規則

1. **不要讓 Mac mini 直接掛 SMB 讀 `journal.sqlite`**。SQLite 在網路檔案系統上的鎖不可靠，會出現「database is locked」或讀到半寫狀態。要讀就讀 **HTTP API**（dashboard 已有 `/api/*`），或由 Windows 每分鐘推一份 `snapshot.json`。
2. **只有 Windows 是 writer**。Mac mini 對交易狀態一律唯讀；它唯一能寫的是 `ai_hold.json`（且只能寫 `hold=true`）。
3. **兩台都要對時**。跨機器的事件對帳（誰在幾點做了什麼）沒有同步時鐘就無法追。

### 9.3 這台 Mac mini 剛好解決「異地心跳」

`FUNCTIONAL §13.6` 說「本機 watchdog 在機器死掉時會一起死」。Mac mini 是獨立電源、獨立網路的另一個觀察者：

- Windows 每 15 分鐘打一次 `/api/status`（或發 Telegram 心跳）。
- Mac mini 的 cron/DSH 每 5 分鐘檢查「最後一次心跳時間」；超過 30 分鐘 → S0。
- 這樣「Windows 當掉」與「Windows 正常但沒交易」在外部看起來不一樣。

> 這是零成本的架構升級：你已經有的機器，正好補上全自動交易最關鍵的單點故障。

### 9.4 MTWN 延時 = 上實盤的硬 gate

你現在是「台灣即時 + MTWN 延時」的監控。這代表**目前不可能做即時價差交易**——用落後的 MTWN 算出來的 Z 去下單，等於用 15 分鐘前的價格決定現在的方向。

架構上不要靠「記得別下單」，要靠機制：

| 做法 | 內容 |
|---|---|
| `QuoteSource.freshness()` | 每個來源回報「這筆報價幾秒前的」 |
| 策略宣告容忍度 | `max_staleness_ms`（價差策略可能要 < 5,000ms） |
| 風控自動擋 | 任一腿超過容忍度 → `DEGRADED`（禁新倉），**但允許平倉/停損** |
| 上線 gate | 沒有即時 MTWN 時，`live` 模式啟動即拒絕（比照三道鎖） |

這樣「MTWN API 還沒好」就只是「不能上實盤」，而不是「可能不小心用延時資料交易」。

---

## 10. 進度快照（2026-12-11）— 動手前先看這一節

> 目的：**避免重複工作**。以下每一項都有檔案證據；「已完成」的東西不要再做一次。

### 10.1 已完成（不要重做）

| # | 項目 | 證據 | 備註 |
|---|---|---|---|
| 1 | TWN 1 分 K 資料集 | `data/sgx/twn/manifest.json`（849,576 根、2024-01-02 ~ 2026-11-26、756 交易日） | 來自 SGX 官方 tick，含下載 pipeline |
| 2 | TXF 1 分 K + 匯率 | `data/intraday/TXF_1min*.csv`、`data/sgx/usdtwd_full.csv` | |
| 3 | **5 分鐘級價差回測** | `scripts/backtest_5min_spread.py`（161 行，含換月排除、凌晨排除、日線 W10 baseline shift(1)） | IS/OOS、成本 6–15bp、逐年穩定性都做過 |
| 4 | 回測報告 | `docs/research/5min_spread_backtest_2026-12.md` | OOS entry 3.0 = +2723bp；15bp 成本仍正 |
| 5 | **參數定案** | 進 2.5 / 出場即時 Z 收斂 1.5 / -3% 停損 / 6bp | 已寫進 `monitor_spread.py:50-55` |
| 6 | 即時監控（paper） | `scripts/monitor_spread.py`（daemon、pre_alert、position.json、paper_trades.csv、Telegram） | 日盤已重開（2026-12-15，MDC 即時價；2026-12-24 起另有分批平倉） |
| 7 | 執行監督 | `scripts/supervise_spread.py`、`watchdog_spread.py`、`compare_live_backtest.py` | |
| 8 | 日報與圖表 | `scripts/daily_summary.py`、`chart_spread.py`、`chart_live.py` | |
| 9 | Windows MDC 探路 | `tools/windows_mdc/`（x64 DLL 已驗） | 主線未接 |
| 10 | 靜態檢查 | `ruff` + `mypy` 已上（`pyproject.toml`）、214+ 測試 | |
| 11 | **交易層二選一 factory** | `broker/factory.py`（`make_broker(name="shioaji"\|"kgi")`）+ `config.yaml` 的 `broker:` 欄位 + `cli.py` 改用它 | 2026-12-17；`KgiBroker` 待接 |
| 12 | **看盤層二選一 factory** | `monitor/quote_source.py`（`make_quote_source()`）+ `ShioajiMdcQuoteSource`（TXF/MDC/FX） | 2026-12-17；`KgiQuoteSource` 待接 |
| 13 | **策略純邏輯抽離** | `monitor/signal.py`（`compute_spread`/`decide_signal`）+ `tests/test_spread_signal.py` | 2026-12-17；純函數、可測 |
| 14 | **monitor 三層脫鉤** | `monitor_spread.py` 改用 `make_quote_source` + `compute_spread` + `decide_signal` | 2026-12-17；驗證 MDC 即時價正常 |

### 10.2 未完成（可以做，且不重複）

| # | 項目 | 現況 | 屬於 |
|---|---|---|---|
| 1 | 進場確認（Z 持續 N 根） | 文件列為待做 | 策略 |
| 2 | 實盤延遲 / 限價預掛 | 文件列為待做 | 執行 |
| 3 | MTWN 即時報價 API | 另一個工作區待辦 | 資料 |
| 4 | 價差參數集（1:18、s 定義、w） | **repo 內 0 筆 MTWN**，只存在對話裡 | 治理 |
| 5 | 兩腿執行 / legging 防護 | 無 | 執行 |
| 6 | journal 整合 | 腳本全走 CSV | 觀測 |
| 7 | 無人值守機制（ai_hold、異地心跳） | 無 | 營運 |

### 10.3 我原本的 M1–M7 有兩項會重複，已修正

| 原步驟 | 問題 | 修正後 |
|---|---|---|
| M1 定義 `SpreadSpec` | **s 的公式已在 3 處各寫一次**（`monitor_spread.py:55`、`backtest_5min_spread.py:18`、`chart_spread.py`）→ 不是「新定義」，是「去重」 | 抽成單一 `SpreadSpec`，三處改 import；不改公式 |
| M2 寫 `SpreadStrategy` | **回測邏輯已存在**（`backtest_5min_spread.py` 的 `run_backtest`）；重寫等於再造一份 | 把現有邏輯**搬進** `strategy/spread_zscore.py`，並用原腳本當 parity oracle（同資料跑兩邊，逐筆比對 `entry_t/exit_t/pnl`） |
| M3 `QuoteSource` | yfinance 直接呼叫在 4 支腳本 | 同上：抽介面，不改行為 |
| M4/M5 兩腿 broker | 真的沒有 | 照原計畫 |
| M6 排程切換 | 真的沒有 | 照原計畫 |

> 判準：**凡「公式已存在」的一律搬移 + parity 驗證；凡「能力不存在」的才新寫。**

### 10.4 兩份文件已經過期（別照做）

| 文件 | 它說 | 實際 |
|---|---|---|
| `docs/plan/SPREAD_ARBITRAGE_ROADMAP.md` | β≈0.90、Z±2 進出、階段 1「未完成」 | 已到 5min 回測 + 即時 Z 出場 + 監控上線；該文件停在 11 月 |
| `docs/plan/MANAGEMENT_PLAN.md` | 「TWN 實盤要 IB」 | 現在是 SPF MDC / MTWN 路線 |

### 10.5 一個必須先釐清的模型落差（不是重複工作，是對不上）

回測的損益是 `Δs`（log ratio，w=0.25）；實際部位是 18 口 MTWN（USD，FX 100%、名目覆蓋 93%）。兩者的差 ≈ `(1−0.93)×Δln(TXF) + 0.75×Δln(FX)`，以 FX 年波動 5–6% 估，**追蹤誤差約 3–4%/年**——相對 OOS 年化約 13%，是 25% 的量級。

這不需要重跑回測；需要的是**一個換算層**：把回測的 bp 報酬轉成「實際 18 口部位」的 TWD 報酬，並在 paper 對照時用同一個換算。
