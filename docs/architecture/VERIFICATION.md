# 程式 ↔ 功能架構 逐項檢核（Verification）

> 2026-12-12｜對象：遷移包 `bb887b2` + 本機修正 `218689b`（未 push）
> 基準：[FUNCTIONAL_ARCHITECTURE.md](FUNCTIONAL_ARCHITECTURE.md)（功能/職責/流程規格）、[CODE_MAP.md](CODE_MAP.md)（程式對應）
> 方法：對 `src/`（113 檔）、`scripts/`（157 檔）、`tools/`、`config/`、`tests/`、`.dsh/skills/` 做 docstring 全掃，逐檔歸到 F1–F10 與 L1/L2/L3。

---

## 0. 結論先講

**功能涵蓋率高，但「價差主力」沒進引擎，走的是另一條腳本管線。** 我的 FUNCTIONAL_ARCHITECTURE 是「目標規格」，實際程式是「引擎軌（個股期貨）很完整、價差軌（主力）很原始」。差異不是「缺功能」，是**兩套並存、主力那套沒接上風控/journal/lock**。

| 狀態 | 意義 | 佔比（粗估） |
|---|---|---|
| ✅ 相符 | 架構有、程式有、接線對 | ~40% |
| 🔶 半套 | 架構有、程式有、但接錯線／只掛在非主力軌 | ~35% |
| ⬜ 未實作 | 架構是規格、程式還沒有（to-be） | ~20% |
| ➕ 多出來 | 程式有、架構未強調（研究資產） | ~5% |

---

## 1. 模組總量

| 目錄 | 檔案數 | 性質 | 主要歸屬 |
|---|---:|---|---|
| `src/tw_futures/` | 113 | 套件（引擎/風控/券商/資料/策略/特徵/研究） | L1 為主 |
| `scripts/` | 157 | 營運常駐 + 資料抓取 + 研究 | L1/L2 混合 |
| `tools/` | 3 + `live_chart/`×4 | windows_mdc、live_chart | 資料 |
| `config/` | 9 `.yaml` | 參數 | L3 |
| `tests/` | 67 | 測試 | 治理 |
| `.dsh/skills/` | 5 | AI 知識 | L2 |
| `docs/` | 139+ | 文件 | 治理 |

---

## 2. 逐功能域檢核

### F1 市場資訊（行情接入、正規化、品質、商品主檔）

| 檔案 | 狀態 | 說明 |
|---|---|---|
| `data/shioaji_feed.py`、`data/csv_feed.py`、`data/synthetic.py`、`data/replay.py`、`data/aggregator.py`、`data/base.py` | ✅ | 引擎軌資料源齊全 |
| `data/sgx_twn.py`、`scripts/fetch_twn_minute.py`、`scripts/align_taiex_twn.py` | 🔶 | 富台指資料在，但**腳本軌直接 `import yfinance`**（`monitor_spread.py:37`），沒有統一 `QuoteSource` |
| `stream_quality.py`、`quality.py`、`quality_gate.py`、`data_contracts.py`、`data/requirements.py` | 🔶 | 品質層很完整，但只掛引擎；價差腳本沒用 |
| `contracts.py`、`constants.py`、`limits.py`、`costs.py` | ✅ | 商品規格（個股期貨） |
| `tools/live_chart/`、`tools/windows_mdc/` | 🔶 | 富台指即時報價的探路，尚未接進主線 |

### F2 策略與指標

| 檔案 | 狀態 | 說明 |
|---|---|---|
| `strategy/base.py` + 7 家族（`ma_cross`、`mean_reversion`、`pbd`、`market_profile_80`、`opening_range_breakout`、`range_reversal`、`rsi_kd_macd`） | ✅ | 引擎軌策略介面完整，**但全部是「個股期貨」策略** |
| `strategy/indicators.py`、`stop_overlay.py`、`volume_profile.py` | ✅ | |
| `features/*`（atr/bollinger/kd/macd/rsi/opening_range/prior_day/weekly_vp） | ✅ | FeatureStore |
| **價差策略** | ⬜ | **不在 `strategy/` 裡**；寫死在 `scripts/monitor_spread.py`（Z、進出場、停損全在腳本） |
| `scripts/backtest_5min_spread.py` | 🔶 | 價差回測獨立存在，與 monitor 是**兩份** Z 公式 |

### F3 執行（風控、下單、成交確認、帳務）

| 檔案 | 狀態 | 說明 |
|---|---|---|
| `engine/kernel.py`、`engine/live.py`、`engine/backtest.py` | ✅ | 引擎軌唯一送單出口 |
| `risk/manager.py`、`limits.py` | 🔶 | 風控完整，但**價差腳本完全沒呼叫** |
| `broker/base.py`、`paper.py`、`shioaji.py`、`ledger.py` | ✅ | 券商層完整（含 `reconcile_orders`、`list_positions`、margin） |
| `execution/{kill_switch,router,officer,order_state,restart,resume,faults,models}.py` | 🔶 | **第二條送單路徑**（router/officer 只有測試在用）；但有 `resume.py`（fail-closed crash recovery）是加分 |
| **兩腿價差執行 + legging** | ⬜ | `SpreadSpec`/`SpreadBroker` 不存在 |

### F4 保護（Kill switch、日虧上限、急停處置）

| 檔案 | 狀態 | 說明 |
|---|---|---|
| `execution/kill_switch.py`、`engine/live.py`（KILL_SWITCH 檢查）、`risk/manager.py`（日虧上限） | 🔶 | 只保護引擎；**`monitor_spread.py` 沒有 kill switch、沒有 lock、沒有日虧上限** |
| `runner.py`（lock） | 🔶 | 只被引擎用；價差腳本可跑兩份 |

### F5 觀測（journal、心跳、健康檢查）

| 檔案 | 狀態 | 說明 |
|---|---|---|
| `storage.py`（TradeJournal）、`monitoring/snapshot.py`、`ops/read_model.py` | 🔶 | 引擎軌有 journal；**價差腳本寫 CSV（paper_trades.csv）+ position.json，不進 journal** |
| `scripts/data_steward.py`、`ops_monitor.py`、`watchdog*.py` | 🔶 | 健康檢查散在各腳本，無統一入口 |
| **cycle_id** | ⬜ | 無「交易週期」概念 |

### F6 通訊（推播、雙向、分級）

| 檔案 | 狀態 | 說明 |
|---|---|---|
| `notify.py`、`scripts/telegram_bot.py`、`telegram_reply.py` | 🔶 | **6 處各自呼叫 Telegram API**（notify.py + daily_summary + monitor_spread + telegram_bot + watchdog ×2） |
| S0–S3 分級 | ⬜ | 無 |

### F7 研究（回測、穩健性、治理）

| 檔案 | 狀態 | 說明 |
|---|---|---|
| `engine/backtest.py`、`walkforward.py`、`multi_walkforward.py`、`research/*`、`scripts/research_*.py`（30+）、`scripts/vcp_*.py`（16）、`scripts/basis_*.py`、`scripts/pullback_*.py`、`scripts/sector_*.py` | ➕ | **大量研究資產**，但多屬「個股期貨/VCP/basis/trend ensemble」舊軌，與價差主線無直接關係 |
| `lookahead_gate.py`、`ensemble_validate.py`、`portfolio_validate.py` | ✅ | 前視 gate、CSCV/PBO 都有 |
| `.dsh/skills/*`（hard-constraints 等） | ✅ | AI 治理知識 |

### F8 呈現（K 線、24/7 面板、報表）

| 檔案 | 狀態 | 說明 |
|---|---|---|
| `dashboard.py` + `web/dashboard.html`、`monitoring/snapshot.py` | 🔶 | 引擎軌面板；**不顯示價差主線**（read_model 有部分） |
| `scripts/chart_spread.py`、`chart_live.py`、`chart_tool.py` | 🔶 | 價差圖表用 lightweight-charts，但 `chart_live.py:24` 仍寫死 `/Users/...` |
| `tools/live_chart/` | ✅ | 新增：行情→K 線（可跑） |
| 24/7 常駐、多帳戶總覽 | ⬜ | 無 |

### F9 憑證與安全

| 檔案 | 狀態 | 說明 |
|---|---|---|
| `security.py`、`scripts/setup_credentials.py`、`.env` | 🔶 | `setup_credentials` 用 `chmod 0600`（Windows 無效）；`.env.example` 缺 `FINMIND_TOKEN` |
| 三道鎖（`cli.py`、`config.py`） | ✅ | production/simulation/`--confirm-live` |

### F10 排程與平台

| 檔案 | 狀態 | 說明 |
|---|---|---|
| `scripts/*.plist` ×4 | 🔶 | macOS launchd；Windows 對應已寫進 MIGRATION_WINDOWS.md |
| 時區/交易日曆（`data/calendar.py`、`data/session.py`） | 🔶 | 靠主機本地時區，未強制 `Asia/Taipei` |
| 備份 | ⬜ | 無 |

---

## 3. 分層檢核（L1 / L2 / L3）

| 層 | 相符 | 越界／問題 |
|---|---|---|
| **L1 交易核心** | ✅ 引擎軌乾淨：`strategy→risk→kernel→broker→journal`，風控先於下單，單一送單出口 | ⚠️ **`monitor_spread.py` 是第二個「L1」**：自做風控（腳本常數）、自做紀錄（CSV）、自做通知，且無 lock/kill switch/journal |
| **L2 AI 監管** | 🔶 零件齊（supervise/watchdog/compare/報表） | ⚠️ 無 `ai_hold`（棘輪）、無事件驅動（靠排程輪詢）、通知未分級 |
| **L3 人** | ✅ 三道鎖、setup_credentials、config_check | ⚠️ `.env` 目前在 `C:\Users\Public\...`（世界可讀），需注意 |

**最重要的結構性差異**：功能架構說「風控→kernel→journal 是唯一路徑」，但**實際主力（價差）走的是腳本路徑，完全繞過那條路**。這與 CODE_MAP §2 的「兩條互不相通的管線」一致，至今未變。

---

## 4. 差異清單（含應對方式）

| # | 差異 | 影響 | 應對方式 | 優先 |
|---|---|---|---|---|
| Δ1 | 價差策略在 `monitor_spread.py`，不在 `strategy/`；Z 公式有 3 份 | 回測/live 漂移；換策略要動營運腳本 | 抽 `strategy/spread_zscore.py` + 三處去重（CODE_MAP M2） | P0 |
| Δ2 | 主力腳本無 kill switch / lock / 風控 / journal | 停不掉、可跑兩份、無法稽核 | 決定「收斂進引擎」或「把風控抽 library 給腳本」（見決策 D-1） | P0 |
| Δ3 | 執行有兩條路徑（kernel vs execution/router+officer） | 有人接上 officer 就繞過風控 | 收斂成一條（保留 kernel） | P1 |
| Δ4 | 兩腿價差執行/legging 未實作 | 單腿裸露風險 | 待 MTWN 即時源到位，實作 `SpreadBroker` | P1 |
| Δ5 | 6 份 Telegram 實作、無分級 | 告警不可信、會疲勞 | 收斂 `alerts.py`（S0–S3） | P1 |
| Δ6 | 狀態/紀錄多套（status.json、spread_signal.json、position.json、paper_trades.csv） | 單一 writer 不成立 | 併入 journal + status（CODE_MAP S5） | P1 |
| Δ7 | 無人值守機制（ai_hold、異地心跳、自動恢復）不存在 | 做不到「無人類」 | 依 FUNCTIONAL §13 實作；Mac mini 當異地心跳 | P2 |
| Δ8 | TWD 換算層不存在；回測報酬用 Δs | paper 對照失真 | 加換算層（決策 D-4） | P1 |
| Δ9 | `.env.example` 缺 FINMIND_TOKEN；`setup_credentials` 用 chmod | 新機重建漏 token；Windows 無保護 | 補欄位 + Windows 用 icacls | P1 |
| Δ10 | `chart_live.py:24` 寫死 `/Users/shiuclaire/...` | Windows 上壞 | 改 `Path(__file__).parents[1]` | P1 |
| Δ11 | 舊軌研究腳本（VCP/basis/sector/trend）百餘支 | 認知負擔、誤導 | 歸檔或標記（決策 D-2） | P2 |
| Δ12 | 文件版本漂移（roadmap/management plan 過期） | 誤導 | 標記 superseded | P2 |
| Δ13 | 資料目錄結構待確認（Public 資料夾有頂層 `paper/`、`sgx/`） | 若對不上 `data/sgx/` 會找不到檔 | 等複製完成後核對 | P0 |

---

## 5. 決策清單（請逐項跟我確認）

| # | 決策 | 選項（建議加粗） |
|---|---|---|
| **D-1** | 價差主線「收斂進引擎」還是「風控抽 library 給腳本」？ | **(a) 進引擎**（繼承風控/journal/lock/kill switch）；(b) 腳本為主，抽 library |
| **D-2** | 個股期貨舊軌（7 策略 + VCP/basis/sector/trend 上百腳本）如何處理？ | (a) 全封存 `archive/`；(b) 保留不動；(c) 刪除 |
| **D-3** | 停損空間（`s` vs `TWD`）——回測/實盤停損語意 | (a) 只用 s；(b) 只用 TWD；(c) 兩者先到先觸發 |
| **D-4** | 要不要加「TWD 換算層」（回測 Δs → 實際 18 口部位 TWD 報酬）？ | (a) 要；(b) 不要 |
| **D-5** | 1:18、s 定義、w=0.25、成本 6bp 寫進 `config/spread.yaml`？ | (a) 要（建議）；(b) 留在程式 |
| **D-6** | 兩套執行路徑收斂 | (a) 保留 kernel、刪 router/officer；(b) 反過來 |
| **D-7** | 無人值守機制（ai_hold/異地心跳/自動恢復）現在做還是後做？ | (a) 後做（先搬完+paper）；(b) 現在做 |
| **D-8** | `.env` 放 Public 資料夾的安全風險 | (a) 改用使用者資料夾 + icacls；(b) 接受現況 |
| **D-9** | 資料目錄結構：以 repo 的 `data/sgx/` 為準，還是照 Public 資料夾現狀調整？ | (a) 以 repo 為準（建議） |

---

## 6. 實盤安全清單（P0–P2，與外部審查對齊）

> 2026-12-12 採納一份外部審查（「從管線 B 轉實盤」的 P0/P1/P2）。結論：它與本文件 Δ2/Δ4 及 FUNCTIONAL §13 的三層防線**幾乎一一對應**；差異只在它把「安全」放在「結構收斂」之前。以下把它併進既有的架構決策，並標出**已存在於引擎**（不用重做）的部分。

| 項目 | 外部審查要點 | 現況位置 | 新增／已存在 |
|---|---|---|---|
| **P0 Reconcile** | 啟動 + 送單前查券商實際庫存/Working Orders；不一致 → 停機 + 告警 | ✅ 引擎已有：`broker/shioaji.py:207,766`、`engine/live.py:536`、`execution/officer.py:30` | 已存在（引擎）→ 腳本缺 |
| **P0 Legging** | 第二腳 2–3 秒超時 → 撤單補單或回沖第一腳 | ⬜ 無實作；政策見 CODE_MAP §8.2 | 新增 |
| **P0 RunnerLock** | .lock 寫 PID，啟動前檢查 | ✅ `runner.py`（本回合已修 Windows bug） | 已存在（引擎）→ 腳本缺 |
| **P0 Order rate/count limit** | 每分鐘最多 X 筆、每日上限 Y，超過急停 | ⬜ 兩邊都沒有 | **新增（本文件補充）** |
| **P0 KILL_SWITCH** | 每輪檢查；偵測到只准平倉、禁開新倉 | ✅ `execution/kill_switch.py`、`engine/live.py` | 已存在（引擎）→ 腳本缺 |
| **P1 Daily Loss Limit** | 開盤記 equity，日虧 > 2–3% 熔斷 | ✅ `risk/manager.py`（`max_daily_loss_pct`、`should_halt`） | 已存在（引擎）→ 腳本缺 |
| **P1 Stale & hours guard** | tick 過期 > 2s 拒單；避開開收盤、bid-ask 過寬暫停 | 🔶 `stream_quality.py`、`risk/manager.py:in_session`；**bid-ask 過寬無 gate** | 部分存在 + 新增 bid-ask gate |
| **P2 動態停損 + 時間停損** | Hard stop 保留；加 Time Stop（超過半衰期未收斂就離場） | 🔶 動態停損有（`stop_overlay.py`、`paper_exit.py`）；**Time Stop 無** | 部分存在 + 新增 Time Stop |
| **P2 TradeJournal** | 下單前 Z、雙腳 bid/ask、單號、成交均價、手續費入結構化日誌 | ✅ `storage.py`（SQLite journal） | 已存在（引擎）→ 腳本缺 |

**三個本次新補上的缺口（我原本沒寫清楚）**：
1. **下單速率/次數上限**（防「瘋狗流」狂送單）→ 補進 FUNCTIONAL §13.3 與風控。
2. **時間停損**（均值回歸策略超過半衰期未收斂 → 離場）→ 補進出場規則。
3. **bid-ask 過寬暫停進場** → 補進資料品質 gate。

**落地路線（與 D-1 的關係）**：這份審查其實就是「選項 (b) 的漸進版」。建議**採納它的優先順序**（先 P0/P1 求安全上線），但把「剪貼進 monitor_spread.py」改成「**抽成可 import 的 protection 模組**」——同一份程式今天給腳本用、明天給引擎用，不重做。這樣它與「D-1 選 (a)」不衝突：安全現在補、結構之後收斂。
