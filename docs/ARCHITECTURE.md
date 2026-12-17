# 架構與設計決策

> ⚠️ **已封存（2026-12-17）**：本文件描述 v0.1.0「個股期貨引擎」架構，該引擎已於 2026-11-29 封存（見 [ARCHIVE_2026-11-29.md](ARCHIVE_2026-11-29.md)）。
> 現況架構（TXF×TWN 價差）請看 [docs/architecture/](architecture/)：入口是 [C4_ARCHITECTURE.md](architecture/C4_ARCHITECTURE.md)、功能責任見 [FUNCTIONAL_ARCHITECTURE.md](architecture/FUNCTIONAL_ARCHITECTURE.md)、程式碼對應見 [CODE_MAP.md](architecture/CODE_MAP.md)。

本文件說明 `tw-futures-trader` v0.1.0 的設計、假設、與先前研究藍圖的關係。

---

## 1. 設計原則

1. **風控先於策略，策略先於 AI**
   任何策略訊號都必須通過 `RiskManager`；策略沒有權限直接決定口數或下單。
2. **可替換的邊界**
   資料源（`DataFeed`）、券商（`Broker`）、策略（`Strategy`）都是介面，
   回測與實盤共用同一套引擎邏輯。
3. **不寫死會變動的規格**
   保證金比率、手續費、稅率、tick、夜盤適用清單全部參數化。
4. **單機優先**
   不用 Kafka/K8s/微服務；用 Python 標準庫 + SQLite + 一個 process 解決。
5. **可稽核**
   每個決策（why）、委託、成交、損益都寫入 SQLite，且有 run_id。

---

## 2. 分層與依賴方向

```
cli.py
  └── engine/ (backtest, live)
        ├── strategy/  (純訊號)
        ├── risk/      (否決層)
        ├── broker/    (paper, shioaji) ── data/
        ├── data/      (synthetic, csv, shioaji, aggregator)
        ├── metrics.py
        ├── storage.py (SQLite)
        ├── notify.py  (Telegram)
        └── dashboard.py (唯讀 Web 面板；讀 SQLite / status.json / logs)
```

依賴方向由外向內：`engine` 依賴所有層，但 `strategy`/`risk` 不依賴 `broker`，
`data` 不依賴 `engine`。這讓策略可以單獨測試（見 `tests/test_strategy.py`）。

---

## 3. 三種模式的事件流

### 3.1 回測（`BacktestEngine`）

```
load 1分K → resample 成 N 分K → 建立 timeline
for 每根 K 棒 ts:
    1. 換月檢查（到期前 N 天 → 平倉）
    2. 執行「上一根收盤」產生的訊號（以本根 open 成交 + 滑價）
    3. 用本根 high/low 檢查停損/停利（停損優先）
    4. 用 close 標記部位
    5. 單日虧損上限 → 平倉、停止當日
    6. 收盤後呼叫 strategy.on_bar() → 產生下一根訊號
    7. 收盤前（13:30）強制平倉
    8. 記錄 equity
```

**避免 lookahead 的關鍵**：
- 策略看到的是「已收盤」的 bar，訊號只能下一根開盤成交。
- 停損/停利用 bar 的 high/low，屬於 bar 內事件，不會用到未來資料。

### 3.2 模擬交易（`LiveEngine` + `PaperBroker`）

```
Shioaji tick callback → queue → 主迴圈
  ├── tick → BarAggregator → 完成的 K 棒 → strategy.on_bar()
  ├── tick → 停損/停利檢查（逐 tick）
  ├── 成交由 PaperBroker 模擬（最佳買賣價 + 滑價）
  └── 寫入 SQLite / 發 Telegram
```

### 3.3 實盤（`LiveEngine` + `ShioajiBroker`）

與模擬相同，差別只在成交由 `ShioajiBroker` 送出「可成交限價 + IOC」並等待回報。

> 為什麼不用市價單？期交所拒絕 `MKT + ROD`，且市價單在流動性差時滑價不可控。
> 本專案用「最佳買賣價 ± 1 tick 的限價單 + IOC」取代市價單。

---

## 4. 回測模型假設（請務必了解）

| 項目 | 假設 | 影響 |
|---|---|---|
| 成交價 | 下一根 K 棒 open ± `slippage_ticks` | 樂觀/保守取決於設定 |
| 滑價 | 固定 tick 數 | 沒有模擬大單/流動性衝擊 |
| 手續費 | 每口每邊固定金額 | 小型契約手續費占比高，需注意 |
| 交易稅 | 契約金額 × 0.00002，買賣各一次 | 與實務相符 |
| 停損成交 | 觸價即以停損價成交（跳空以 open） | 跳空風險可能被低估 |
| 停利成交 | 觸價即以停利價成交 | 同上 |
| 部位 | 單一標的一次一個部位，不加碼 | 與 v1 策略一致 |
| 換月 | 到期前 `rollover_days` 天平倉，不自動轉倉 | 長期回測會有斷點 |
| 除權息 | 未處理契約調整 | 長期個股期貨回測可能失真 |
| 交易日 | 合成資料只排除週末，未排除國定假日 | 僅影響合成資料 |

---

## 5. Walk-forward 分析

目的：把「參數選擇」與「績效驗證」用時間切開，避免用同一段資料既挑參數又驗證。

```
1. 一次載入完整資料 → SlicedFeed（避免每窗重抓）
2. 以「交易日」切成窗口：
   IS = [i, i+is_days)      OOS = [i+is_days, i+is_days+oos_days)
   每窗往前滾 step_days，或 anchored（IS 從頭累積）
3. IS：對參數網格逐一回測，用 objective（預設 Sharpe）選最佳
   低於 min_trades 的組合降級（避免 1 筆幸運交易勝出）
4. OOS：用該組參數回測，初始權益 = 目前累積權益（模擬複利）
5. 串接所有 OOS 權益曲線 → 計算彙總指標
6. 輸出：每窗參數/績效、參數穩定度、Walk-forward 效率（OOS 年化 / IS 年化）
```

關鍵設計：

- **暖機（warmup）**：每個窗口前先餵 `warmup_days` 天資料給策略累積均線/ATR，
  但引擎在窗口起點前**不交易、不記錄績效**，避免第一根訊號因指標不足而消失。
- **OOS 資金複利**：第 N 窗 OOS 的初始權益 = 第 N-1 窗 OOS 期末權益，
  讓串接後的曲線與實際資金成長一致。
- **參數穩定度**：統計每個窗口選到的參數；若參數每次亂跳，代表參數沒有意義。
- **WFE（Walk-forward Efficiency）**：`mean(OOS 年化) / mean(IS 年化)`；
  IS 年化 ≤ 0 時不計算（比值沒有經濟意義）。
- **步進限制**：`step_days` 必須 ≥ `oos_days`，否則 OOS 區間重疊、串接績效會重複計算。
- **多策略比較**：同一組窗口跑多個策略，權重作為資金分配，日報酬算相關性；固定權重，不做動態再平衡。

> 限制：walk-forward 只能降低過擬合，不能消除。仍要看多窗口、成本敏感度、
> 以及參數是否穩定；單一 OOS 區間的好績效也可能只是運氣。

### 5.1 多策略比較（compare）

- 同一份資料、同一組 WF 窗口，對每個策略各跑一次 `WalkForward`。
- 每個策略的初始權益 = 總權益 × 權重（權重 = 資金分配），OOS 曲線相加即為組合曲線。
- 以「日報酬」計算策略間相關性；越低越能分散。
- 輸出各策略 OOS 指標、相關性矩陣、組合指標與每策略的 WF 明細。
- 目前只用固定權重（等權或指定），沒有動態再平衡或風險平價。

---

## 6. 風控規則優先順序

`RiskManager.screen_entry()` 依序檢查：

1. 當日是否已停止交易（單日虧損上限）
2. 是否在允許進場時段（開盤緩衝 ∼ 收盤前 cutoff）
3. 是否接近最後交易日（換月窗口）
4. 停損距離是否有效
5. 漲跌停追價保護
6. 風險預算 → 口數
7. 保證金容量 → 口數
8. 單一標的最大口數
9. 取最小值；≤ 0 則否決

任何一項失敗都會寫入 `decisions` 表（含 reason）。

---

## 7. 時間處理（Shioaji 特有陷阱）

Shioaji 歷史行情 `api.kbars().ts` / `api.ticks().ts` 是**奈秒 timestamp**，
但直接 `pd.to_datetime()` 解出的就是**台灣牆鐘時間**，**不要 +8 小時**。
本專案在 `data/shioaji_feed.py` 的 `kbars_to_frame()` 只做 `tz_localize("Asia/Taipei")`，
不移動鐘面時間。

即時行情 callback 的 `tick.datetime` 也已是台灣時間，同樣不再加 8 小時。

---

## 8. 與先前研究藍圖的對照

| 維度 | Gemini 2.5 Pro 藍圖（參考架構 A） | GLM-5.1 修正評估 | 本專案 v0.1.0 |
|---|---|---|---|
| 架構 | Kafka + K8s + 微服務 | Python 單機 → 漸進拆分 | ✅ Python 單機 |
| 語言 | Python + Rust/Go | 純 Python 起步 | ✅ 純 Python |
| 資料庫 | TimescaleDB + PostgreSQL | SQLite → PostgreSQL | ✅ SQLite |
| 消息 | Kafka | Python queue / Redis | ✅ `queue.Queue` |
| AI | LSTM/Transformer/RL | XGBoost + 特徵工程（起步） | ⏳ Phase 3（先不做） |
| 風控 | Phase 2 | Phase 0 | ✅ 第一版就有 |
| 券商 API | 泛指 FIX | 具體 shioaji | ✅ Shioaji 1.7.x |
| 行情 | L2（10–30 萬/年） | L1 起步 | ✅ Shioaji L1 |
| 路線 | 12 個月上實盤 | 4–6 個月極小倉位 | ✅ Phase 1 骨架完成 |

結論：本專案刻意**不**實作 Gemini 藍圖的機構級架構，而是照 GLM 評估的
「風控 → 策略 → AI」順序，先做出可運行、可測試、可稽核的第一版。

---

## 9. 路線圖與止損點

| 階段 | 目標 | 主要工作 | 止損點 |
|---|---|---|---|
| Phase 1（本版） | 可運行骨架 | 資料、券商、策略、風控、回測、paper、日誌 | shioaji 串不起來 → 停下來修基礎 |
| Phase 2 | 可驗證的策略 | 夜盤、自動換月、參數優化、3–5 個策略、成本敏感度（walk-forward 與 2 策略比較已完成） | 扣成本後全部不賺 → 重新思考策略 |
| Phase 3 | AI 輔助 | XGBoost 方向過濾器、SHAP、特徵 pipeline（AI 只當濾網） | 樣本外沒有增量 → 回純規則 |
| Phase 4 | 小資金實盤 | 1 口開始、監控儀表板（已提供本機 dashboard）、週/月績效報告、斷線重連 | 一週虧損 > 保證金 10% → 回模擬 |

---

## 10. 設計決策記錄（ADR 摘要）

### ADR-1：不使用 backtrader / vectorbt
自建事件驅動回測（約 300 行），因為：
- 需要精確控制「下一根開盤成交」與台灣期貨成本模型。
- 需要與 live engine 共用同一套 Strategy/Risk 介面。
- 減少外部依賴與版本相容問題。

### ADR-2：不用市價單，改用限價 IOC
期交所拒絕 `MKT + ROD`；限價 IOC 可控制最差成交價，避免極端滑價。

### ADR-3：SQLite 而非 PostgreSQL
Phase 1 單機、資料量小（每日數千筆），SQLite 零維運。
未來多策略/多帳戶再遷移 PostgreSQL。

### ADR-4：策略不決定口數
策略只看價格；口數由 RiskManager 依「風險預算 + 保證金 + 上限」計算。
這樣更換策略不會破壞風控。

### ADR-5：預設小型契約（QFF）做示範
台積電期貨（CDF）一口保證金約 40 萬（以 1,500 元計），對 100 萬資金太重；
小型契約（QFF，100 股）保證金約 2 萬，適合小資金起步與教學。

### ADR-6：三層安全開關
`production: true` + `ENABLE_LIVE_TRADING=true` + `--confirm-live` 缺一不可，
避免設定檔誤改就真的下單。

### ADR-7：Walk-forward 用交易日切窗、OOS 串接資金
- 用「交易日 index」而非日曆日切窗，避免週末/假日造成窗口長度不一。
- 每個窗口前加 warmup，但引擎在窗口起點前不交易，兼顧指標正確性與績效純度。
- OOS 以「上一窗期末權益」當初始權益，讓曲線可累積。
- 參數選擇只看 IS；OOS 只跑一次；避免在 OOS 上反覆調參（那會讓 OOS 失效）。

### ADR-8：多策略比較用固定權重，先當「診斷工具」
- 目的是看策略之間是否互補（相關性）與組合是否改善風險，而不是做正式資產配置。
- 固定權重（等權或指定）可避免「用歷史最佳化權重」造成另一層過擬合。
- 真正的資金分配（波動率目標、風險平價、動態再平衡）留到有實盤資料後再做。

### ADR-9：監控用唯讀本機 Web，而不是遠端控制面板
- Phase 1 的目標是「看得懂交易過程」，不是遠端操作。
- 唯讀 + 只綁 127.0.0.1 + 無認證，可以把安全風險降到最低。
- 狀態以 `status.json` 心跳輸出，任何外部工具（甚至另一支程式）都能讀。
- 若未來要遠端操作，必須另外設計認證、授權、審計與雙人覆核，不能直接把這個面板開放。

---

## 11. 已知限制與後續工作

優先順序建議：

1. **夜盤支援**（CDF/QFF 有夜盤，但跨午夜時段要處理日期與每日重置）
2. **自動換月 roll**（目前只平倉，不轉倉）
3. **契約調整處理**（除權息會改變契約乘數）
4. **部分成交處理**（改單/剩餘量）
5. **參數優化**（貝氏/遺傳演算法；walk-forward 已有網格版）
6. **監控儀表板**（Prometheus/Grafana 或簡單 Web）
7. **多策略/多商品組合**（目前只有固定權重比較，沒有即時多策略執行）
8. **dashboard 沒有登入機制**（刻意設計成本機唯讀；遠端請用 SSH tunnel）
8. **AI 濾網（XGBoost）**

---

## 12. 監控與可視化

| 管道 | 內容 | 即時性 | 用途 |
|---|---|---|---|
| SQLite journal | runs/decisions/orders/fills/trades/equity/research | 寫入即時 | 事後稽核、dashboard 資料源 |
| `data/status.json` | 權益、持倉、最後事件、錯誤次數、心跳 | 每根 K 棒/成交/30 秒 | 即時監控、外部系統整合 |
| `logs/*.log` | 系統訊息、錯誤、下單結果 | 即時 | 除錯與追蹤 |
| Telegram | 成交、風控觸發、緊急停止 | 即時 | 手機通知 |
| dashboard | 上述資料的網頁整合視圖 | 3 秒輪詢 | 本機看交易過程 |

`dashboard` 的設計取捨：

- **只用標準庫**（`http.server` + `sqlite3` + 原生 HTML/JS/Canvas），不新增依賴、不用 CDN。
- **唯讀**：只提供 `GET /api/runs`、`/api/run`、`/api/status`、`/api/logs`、`/api/health`，
  沒有任何下單/改單端點；緊急停止仍走 `KILL_SWITCH` 檔案。
- **只綁 127.0.0.1**：沒有登入機制，不應對公網開放；遠端請用 SSH tunnel/VPN。
- **狀態檔原子寫入**（tmp + `os.replace`），避免 dashboard 讀到半截 JSON。
- **研究結果**：walk-forward / compare 會把 OOS 權益與交易寫進 equity/trades，
  摘要寫進 `research` 表；dashboard 會多出「研究結果」面板。
- **Run 資訊**：journal 的 `config_json` 存結構化設定（資料源、策略參數、風控、成本），
  dashboard 直接渲染，不必再翻設定檔。
- **錯誤集中**：`status.json` 增加 `error_count` / `last_error` / `last_error_at`；
  面板會用紅色橫幅顯示。
- **綁定保護**：`--host` 非 127.0.0.1 時必須加 `--allow-remote`，避免不小心把
  無認證面板開到公網。
- 為什麼不用 Grafana/Streamlit：Phase 1 是單機、零維運；等長時間實盤/多策略再考慮
  Prometheus + Grafana。

---

## 13. 檔案責任對照

| 檔案 | 責任 |
|---|---|
| `config.py` | YAML → dataclass，驗證與 env 展開 |
| `constants.py` | 台期所規格常數、tick 函式 |
| `contracts.py` | 契約乘數、保證金、損益、換月窗口 |
| `models.py` | 純資料結構（與券商無關） |
| `data/base.py` | 標準格式、resample、交易日過濾 |
| `data/aggregator.py` | tick → N 分 K（live） |
| `broker/paper.py` | 本地撮合與帳務 |
| `broker/shioaji.py` | 登入、契約解析、行情訂閱、下單、部位同步 |
| `risk/manager.py` | 進場前檢查、口數、停損停利、單日虧損 |
| `engine/backtest.py` | 回測事件迴圈與報告輸出 |
| `engine/live.py` | paper/live 事件迴圈、Kill Switch、日誌/通知 |
| `storage.py` | SQLite schema 與寫入 |
| `metrics.py` | 績效指標 |
| `walkforward.py` | Walk-forward 視窗、網格搜尋、OOS 串接與報告 |
| `multi_walkforward.py` | 多策略 WF 比較、相關性矩陣、固定權重組合 |
| `dashboard.py` | 本機唯讀 Web 面板（HTTP API + 靜態頁；含研究/錯誤/綁定保護） |
| `web/dashboard.html` | 面板前端（原生 HTML/JS/Canvas） |
| `strategy/ma_cross.py` | 均線趨勢策略（含預設 WF 網格） |
| `strategy/mean_reversion.py` | 布林通道均值回歸策略（含預設 WF 網格） |
