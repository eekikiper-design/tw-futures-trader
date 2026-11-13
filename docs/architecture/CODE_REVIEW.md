# Code Review：交易系統現況

> 日期：2026-11-13 ｜ 範圍：`src/tw_futures/` 全部模組（約 10,100 行）
> 基準：`pytest` 86 passed；`shioaji 1.7.10`；Python 3.9
> 使用 skill：`code-review`（security/performance/correctness/maintainability/testing）+ `karpathy-guidelines`（最小修改、避免推測性抽象）

---

## 1. 整體判斷

**可運行、可回測、可監控，但已進入「功能一直加、架構沒同步」的階段。**

優點：
- 分層概念清楚：data → strategy → risk → broker → engine。
- 風控、交易日誌、dashboard、quality gate、runner 都有實作與測試。
- SQL 使用參數化；dashboard 只綁本機、唯讀；secrets 放 `.env` 且 gitignore。
- 86 項測試是目前最有價值的資產。

主要風險：
- 沒有 git baseline / CI / lint / type check，改動無法安全 review 與回滾。
- engine、dashboard、strategy 之間直接依賴，資料需求與特徵計算散落。
- backtest 與 live 是兩套 execution 邏輯，行為容易漂移。
- 新增策略/資料源/指標時要不斷改核心檔案（硬編碼）。

---

## 2. 主要發現（依嚴重度）

### [已處理] 沒有版本控制 baseline

- 現象：專案目錄原本不是 git repo；無法看 diff、rollback、branch。
- 已處理（2026-11-13）：`git init` + 首個 commit `96e0ed4`；新增 `.github/workflows/ci.yml`。
- 後續：remote / branch protection 尚未設定；CI 尚未在遠端跑過。

### [已處理] Backtest / Live 雙軌 execution

- 位置：`engine/backtest.py:47-422`、`engine/live.py:37-550`
- 現象：entry/exit/stop/target 邏輯各自实作；backtest 的 `_execute/_close` 與 live 的 `_handle_signal/_close_position` 高度重複。
- 已處理（2026-11-13）：新增 `engine/kernel.py` `ExecutionKernel`；backtest/live 的 entry、risk、order、stop/tp、trade record、journal 共用，價格來源/錯誤處理/cooldown/status 保留在引擎 wrapper。
- 驗證：115 tests；2330 ma_cross 回測 -18.30% / 136 筆，與重構前一致。
- 待處理：tick exit、session flatten、rollover、price provider 尚未全部收進 kernel。

### [部分處理] 策略直接計算指標，沒有 FeatureStore

- 位置：`strategy/pbd.py`、`market_profile_80.py`、`ma_cross.py` 等
- 現象：ATR、VP、POC/VAH/VAL、opening range、prior-day levels 各自在策略內維護。
- 已處理（2026-11-13）：新增 `features/`（FeatureStore / MarketView / ATRProvider / BollingerProvider）；backtest/live 已整合，`ma_cross`、`mean_reversion` 改用 shared features，行為不變。
- 待處理：PBD 方框內 VP / RSI/KD/MACD 尚未遷移。
- 建議：依 `FEATURE_STORE.md` 的順序逐步遷移。

### [MAJOR] 策略沒有宣告資料需求

- 位置：`strategy/__init__.py:10-26`、`data/base.py:143-159`
- 現象：策略直接假設 bars/tick 存在；資料源不支援時執行期才失敗。
- 已做：新增 `data/requirements.py`（spec + capability registry）。
- 待做：`DataHub` 依 requirement 驗證並 fail fast；CLI 啟動前檢查。

### [MAJOR] BarAggregator 與 resample_bars 重複实作

- 位置：`data/aggregator.py:13-120`、`data/base.py:100-140`
- 現象：一個處理 live tick→bar，一個處理 DataFrame resample；bucket 規則各寫一次。
- 風險：回測/live K 線邊界不一致。
- 建議：抽 `TimeframeService`，兩邊共用 bucket 規則。

### [MAJOR] Dashboard 直接耦合 SQLite schema

- 位置：`dashboard.py:52-476`
- 現象：`api_runs/api_run/api_quality/api_reports` 直接寫 SQL；UI 知道 table/欄位。
- 風險：schema 改動要同步改 API + HTML；無法換 storage/API。
- 建議：`SnapshotRepository` / `MonitorSnapshot` DTO；dashboard 只讀 snapshot。

### [MAJOR] LiveEngine 的 status builder 混合交易與 UI

- 位置：`engine/live.py:448-517`
- 現象：同一函式組 equity/positions/symbols/quality/config/error，直接決定 dashboard schema。
- 風險：交易層改動影響 UI；UI 需求改動影響交易。
- 建議：`MonitorSnapshotBuilder`；status schema 版本化。

### [MAJOR] quality critical 會連策略出場一起跳過

- 位置：`engine/live.py` `_handle_bar`：`if self.stream_quality.critical: ... else: strategy.on_bar(...)`
- 現象：資料品質 critical 時，策略 `exit` 訊號也不會產生；只剩 tick 停損/停利與收盤平倉。
- 風險：若部位沒有 stop/tp（或策略 exit 是主要出場），可能多抱到收盤。
- 建議：critical 時仍允許 `action == "exit"`，只阻擋新進場。

### [MAJOR] CSV/Streaming 能力驗證與 stale 快取

- 位置：`quality_gate.py`
- 現象：paper/live 只檢查 `data/bars` 快取 CSV；快取可能很舊但仍高分；不檢查 cache freshness。
- 風險：用過期歷史資料通過 gate。
- 建議：preflight 加 `max_cache_age_days`；或改為檢查 live warmup 資料。

### [MAJOR] SQLite schema 沒有 migration

- 位置：`storage.py:_SCHEMA`
- 現象：一直 `CREATE TABLE IF NOT EXISTS`；新增欄位/索引沒有版本。
- 風險：舊 journal 升級不一致；schema drift。
- 建議：`schema_version` table + 簡單 migration list。

### [MAJOR] 沒有 lint / type check / CI

- 現象：沒有 `ruff`、`mypy`、pre-commit、CI pipeline。
- 風險：型別/風格/未使用 import/複雜度無人把關。
- 建議：ruff + mypy（漸進）+ pytest CI；先只檢查新 code。

### [MINOR] `cli.py` 過大

- 位置：`cli.py` 1,148 行、16 個 `cmd_*`
- 現象：argument parsing、商業邏輯、格式化全部混在一起。
- 建議：拆 `cli/` 套件：`backtest_cmd.py`、`live_cmd.py`、`research_cmd.py`。

### [MINOR] `config.py` 過大且 strategy params 無 schema

- 位置：`config.py` 584 行
- 現象：所有 config dataclass + parser 在一起；strategy params 是 `Dict[str, Any]`。
- 建議：拆 config modules；strategy 各自 `Params` dataclass/validator。

### [MINOR] `probe.py` 內建 2330

- 位置：`probe.py:120`
- 現象：probe 寫死個股代碼。
- 建議：參數化 `--symbol`。

### [MINOR] 測試依賴固定時間 / 放寬門檻

- 位置：`tests/test_live_engine.py`（把 quality 門檻設 1e9）
- 風險：避開真實 stale 行為，沒有測到 critical 對交易的影響。
- 建議：注入 fake clock / fake quality monitor，測 critical 時只擋新進場、仍允許 exit。

### [MINOR] quality 分數 heuristic 會誤判無成交分鐘

- 位置：`quality.py`
- 現象：2330 分數 70.8，缺 bar 23% 多為無成交分鐘。
- 建議：分開 `missing_due_to_no_trade` vs `missing_due_to_data_loss`（需 tick/成交量證據）。

---

## 3. Security Review

| 項目 | 結果 |
|---|---|
| SQL injection | ✅ 全部 parameterized |
| Secrets in source | ✅ 無；`.env` gitignored，權限 600 |
| Dashboard auth | ⚠️ 無 auth，但預設只綁 127.0.0.1；`--allow-remote` 需自負風險 |
| XSS | ✅ dashboard 以 `esc()` / `textContent` 輸出 |
| Path traversal | ✅ 無使用者可控檔案路徑 API |
| Report content | ✅ 以 `textContent` 顯示 Markdown |
| Runner lock | ⚠️ PID 可能被重用；建議加 hostname/start time 驗證 |

---

## 4. Performance Review

- `CSVFeed` 每次 backtest 重新讀 24–62 MB CSV；grid/WF 會重複 parse。建議 feed cache / 預載 5 分資料。
- `quality` 對整份 CSV 掃描；backtest gate 每次重掃。建議快取 quality report（mtime+size key）。
- `LiveEngine._write_status` 每根 bar 查 broker equity + 序列化 config detail；可接受但可快取。
- `Dashboard` 每 3 秒查多次 SQL；目前資料量小，可接受。
- `StreamQualityMonitor` 每 tick/bar O(symbol) evaluate；symbol 少，可接受。

---

## 5. 建議的 review/重構順序

1. **git init + 首個 commit + CI（pytest）** — 沒有這個，重構不可控。
2. 修正 quality critical 時仍允許 exit（行為 bug）。
3. 建 `FeatureStore` / `MarketView` 介面（不改策略行為，先接 ATR）。
4. 抽 `ExecutionKernel`，backtest/live 共用。
5. 抽 `MonitorSnapshotBuilder` / `SnapshotRepository`，dashboard 只讀 DTO。
6. Feed registry + capability validation + quality cache freshness。
7. 拆 `cli.py` / `config.py`；加 ruff/mypy。

---

## 6. 建議增加的 skills

目前已使用：

- `code-review`：安全/效能/正確性/可維護性/測試檢查表。
- `karpathy-guidelines`：最小修改、先想再做、避免推測性抽象。

建議後續流程固定使用：

| Skill | 用途 |
|---|---|
| `verification-before-completion` | 宣稱完成前先跑測試/驗證 |
| `systematic-debugging` | 資料流/race/stale 問題的系統性除錯 |
| `writing-plans` | 大型重構先寫計畫與驗收 |
| `test-driven-development` | FeatureStore / ExecutionKernel 重構先寫測試 |
| `python-dataviz` | dashboard 圖表/日報視覺化 |

> 不需要為了「增加 skills」而安裝外部不明套件；先用 catalog 內既有、可信的 skills，並把它們落成團隊流程。

---

## 7. 結論

目前不是「再寫更多策略」的階段，而是：

**先建立可驗證的架構邊界（VCS/CI → 特徵層 → 共用 execution → monitor snapshot → UI 解耦），再談新策略。**

本次已先落地 `data/requirements.py`（策略資料需求 + 資料源能力 registry），作為後續重構的第一塊。
