# OpenClaw 過往成果盤點 — 對本專案架構的借鏡

> 盤點日期：2026-10-31
> 範圍：`openclaw-archive/`（`~/.openclaw/workspace/` 的唯讀 symlink）
> 方式：只讀；未修改 archive。已排除 credentials / config / state / agents。
> 對象：`tw-futures-trader`（台股股票期貨自動交易系統 v0.5.0）

---

## 0. 摘要（先看這段）

1. **最值得借鏡的不是策略，而是工程沉澱**：6-stage 報告管線、資料品質分數與缺值標註、報告索引 DB + HTTP API、UI 的 data-source/Guard 分層、TWSE 市場情境資料。
2. **最直接的架構缺口**：本專案目前沒有「資料品質層」與「報告層」。真實行情接進來後，缺 bar／延遲／重複／零成交量若沒有品質分數與警示，回測與實盤都會失真。
3. **策略知識庫有貨**：Jim Dalton 80% 規則（Market Profile）、VWAP + Footprint 訂單流，適合當下一批策略研究；但需要 30 分 K／逐筆資料與新的指標層。
4. **Kronos 模型可當 Phase 3 的離線濾網**，不建議現在進生產（torch 重依賴、需嚴格 OOS 證明增量）。
5. **不要照搬 MarketView 的 5 大頁／遊戲化 UI**：那是產品化路線，會重蹈 scope creep；本專案應維持「交易、風控、可觀測性優先，UI 唯讀精簡」。

---

## 1. 盤點清單

| 資產 | 內容 | 狀態 | 對本專案價值 |
|---|---|---|---|
| `trading-system/` | Gemini 2.5 Pro 藍圖、GLM-5.1 修正評估、對比框架 | 文件（10 檔） | 已採用為 Phase 1 路線 |
| `pipeline/` | 6-stage 報告管線（fetch → merge → analyze → render），含 schema、容錯隔離、品質分數 | 可運行 | ★★★ 資料層／報告層 |
| `reports/templates/` | 日報標準模板（市場總覽、宏觀、板塊、技術、風險） | 模板 | ★★ 日報格式 |
| `reports/taiwan/` | 台股日報：加權指數、權值股、類股輪動、三大法人 | 範例 | ★★★ 市場情境資料 |
| `scripts/tw_daily_report.py` | TWSE 官方 API 解析（MI_INDEX / BFI82U / T86） | 可運行 | ★★★ 台股 context |
| `scripts/build_report_db.py` + `serve_reports.py` | 報告索引 SQLite + REST API | 可運行 | ★★ 報告索引／API 模式 |
| `scripts/davis_screener.py` | 美股／台股篩選、評分、retry/timeout | 可運行 | ★★ 選標的／資料韌性 |
| `scripts/report_quality_scorer.py` | 報告品質評分（結構、深度、資料） | 可運行 | ★ 報告品質 gate |
| `marketview2/` | UI 架構書、卡片系統、`data-source.js`、`server.js`、indicators | 設計＋部分實作 | ★★★ UI/資料解耦 |
| `marketview/` | 前一代 UI、`serve.py`、stitch 設計稿 | 舊版 | ★ 參考 |
| `kronos-test/` | Kronos K 線 foundation model（4.1M–499M） | 模型測試 | ★★ Phase 3 研究 |
| `knowledge/trading/jim-dalton-80-rule.md` | Market Profile 80% 規則（VAH/VAL/POC） | 知識文件 | ★★ 策略 backlog |
| `memory/2026-07-04` | VWAP + Footprint 訂單流策略框架 | 記憶 | ★★ 策略 backlog |
| `docs/MEMORY.md` | 架構原則、資料源踩坑、cron/ops 教訓 | 長期記憶 | ★★★ 流程／維運 |

---

## 2. 八個可提升架構的方向（依優先序）

### 建議 1（P0，資料層）：加入「資料品質層」

**現況缺口**
`data/shioaji_feed.py` 直接呼叫 `api.kbars()`，遇到缺資料只回空 DataFrame 或丟錯；
沒有記錄「缺幾根、是否有重複、是否零成交量、資料延遲多久」。
一旦接真實行情，壞資料會直接影響訊號、回測與風控。

**可借鏡**
- `pipeline/stages/01_fetch_market.py`：多源回退（primary → alt → missing），每個資料點有 `data_status`。
- `pipeline/stages/04_merge_data.py`：`validate_*` + `quality_score` + `report_tier`（full/partial/basic）+ `validation_warnings`。
- `scripts/davis_screener.py`：`max_retries`、`timeout`、fallback（mootdx → yfinance 的踩坑）。

**建議設計**
```
data/
├── pipeline.py          # fetch → validate → normalize → cache → quality
├── quality.py           # DataQualityReport / score / gate
└── cache.py             # 依 symbol/date 快取（Parquet 或 CSV）
```

- `DataQualityReport`：`rows`、`missing_bars`、`gaps`、`duplicates`、`zero_volume`、`first_ts`、`last_ts`、`source`、`score`、`warnings`。
- 寫入 journal 新表 `data_quality`（run_id, symbol, date, score, warnings）。
- 回測／paper／live 在資料品質 < 門檻時：**拒絕交易並告警**，不要靜默使用。
- Dashboard 顯示資料品質 badge（綠/黃/紅）。

**驗收**
- 人為刪掉 10% bar → quality < 80、dashboard 紅字、回測拒絕。
- Shioaji 斷線重試 3 次後仍失敗 → 明確錯誤，不產生假訊號。

**成本**：約 1–2 天（不含真實資料驗證）。

---

### 建議 2（P1，報告層）：日報／週報 + 報告索引

**現況缺口**
目前只有 `metrics.json` / `summary.txt` / CSV；沒有一份「人看得懂」的每日報告，
也沒有報告索引與 API。P1 匯出功能可以直接用這套。

**可借鏡**
- `pipeline/stages/06_render_report.py`：`merged_data` + `analysis` → 模板 → Markdown。
- `reports/templates/report_template.md`：標準章節與品質要求。
- `scripts/build_report_db.py` + `serve_reports.py`：`reports` 表（date/title/type/lang/summary/content/size）+ REST API。
- `scripts/tw_daily_report.py`：加權指數、漲跌家數、三大法人、類股輪動、權值股。

**建議設計**
```
reporting/
├── daily.py        # 帳戶績效 + 市場情境 + 風控事件 + 資料品質
├── weekly.py       # 週彙總（選配）
├── render.py       # Markdown / HTML 模板（不依賴 LLM）
└── store.py        # journal.reports 表 + 查詢
```
報告內容：
1. 帳戶：期末權益、日/週 PnL、交易筆數、勝率、最大回撤、風控觸發次數。
2. 市場：TAIEX、漲跌家數、三大法人、類股輪動（TWSE 或 Shioaji）。
3. 策略：當日訊號/否決原因、持倉變化、參數版本。
4. 資料品質：缺 bar、延遲、資料源狀態。
5. 明日觀察：財經日曆（可選）。

Dashboard 新增「報告」分頁；輸出 Markdown + 可離線 HTML。

**驗收**
- `python -m tw_futures report --date today` 產出 `reports/daily/2026-10-31.md`。
- Dashboard 可讀取；內容與 journal 數字一致。

**成本**：約 2–3 天。

---

### 建議 3（P1，UI 架構）：Dashboard 卡片化 + DataSource/Guard 分層

**現況缺口**
`web/dashboard.html` 約 400 行，HTML/CSS/JS 與 fetch/render 混在一起；
新增一種卡片（例如研究、報告、資料品質）就要改主結構。

**可借鏡**
- `marketview2/js/data-source.js`：統一 API 入口、失敗降級、Guard 補值。
- `marketview2/UI_ARCHITECTURE.md`：卡片 = 最小內容單元；`renderSkeleton` / `render` / `refreshInterval`。
- `marketview2/server.js`：API 與靜態檔案分離。

**建議設計（漸進，不重寫）**
```
web/
├── dashboard.html      # 只留骨架
├── js/api.js           # DataSource：fetch + fallback + timeout
├── js/guard.js         # sanitize / fmt / isEmpty
├── js/cards.js         # 卡片 registry（status/metrics/equity/trades/research/logs）
└── js/app.js           # 組裝與輪詢
```
- 先在現有 dashboard 抽出 `api.js`，再把區塊改成卡片。
- 不引入框架（React/Vue），維持零依賴。
- 新增卡片只改 registry，不改 HTML 主結構。

**驗收**
- 停掉 API → 卡片顯示「資料暫缺」，不出現 JS 錯誤。
- 新增「報告卡」不需要動 `dashboard.html` 主結構。

**成本**：約 1–2 天（漸進）。

---

### 建議 4（P1，市場情境／選標的）：TWSE context + 股票期貨 screener

**現況缺口**
目前只交易手動設定的 2 個標的；沒有每日市場脈動，也沒有標的篩選。

**可借鏡**
- `scripts/tw_daily_report.py`：TWSE `MI_INDEX`（加權、漲跌家數）、`BFI82U`（三大法人）、`T86`（個股法人）、類股與權值股。
- `scripts/davis_screener.py`：評分模型與 retry/timeout。

**建議設計**
```
market/
├── context.py      # TAIEX、漲跌家數、法人、類股、權值股（每日快取）
└── screener.py     # 股票期貨候選：流動性、ATR、均量、趨勢評分
```
- `context`：每日 14:30 抓一次，寫入 journal 或 JSON，dashboard/報告使用。
- `screener`：以股票期貨契約（成交量/OI）與標的股票（流動性/波動）評分，輸出 top N 候選；config 可選 `auto universe`。
- 資料源優先 Shioaji；TWSE 當備援（免費但需解析）。

**驗收**
- 每日產生 `data/market_context.json`；dashboard 顯示市場卡。
- screener 輸出 top 10，人工確認合理。

**成本**：約 2 天。

---

### 建議 5（P2，策略研究）：Jim Dalton 80% 規則 + VWAP / Volume Profile

**可借鏡**
- `knowledge/trading/jim-dalton-80-rule.md`：昨日 VAH/VAL/POC、開盤在 VA 外、回到 VA 內兩個 30 分 TPO 確認、目標 POC/另一端。
- `memory/2026-07-04`：VWAP（宏觀價值）＋ Footprint（微觀訂單流）、吸收與失衡突破。

**建議設計**
- 新指標：`ValueArea`（POC/VAH/VAL，70%）、`VWAP` + 標準差帶、`VolumeProfile`。
- 新資料：30 分 K（由 1 分聚合）；Footprint 需 tick bid/ask 聚合（Shioaji tick 有 bid/ask）。
- 新策略：`market_profile_80`、`vwap_reversion`；用 WF + 成本敏感度比較與現有策略的相關性。
- 注意：VA/POC 需按「交易日」重置，跨日不可混。

**驗收**
- 與 `ma_cross` / `mean_reversion` 的 OOS 日報酬相關性 < 0.3。
- 扣成本後 WF 仍有正期望，且參數穩定。

**成本**：約 3–5 天（含資料層）。

---

### 建議 6（P2，AI）：Kronos 當離線研究濾網

**可借鏡**
`kronos-test/Kronos`：K 線 foundation model（Kronos-mini/small/base），輸入 OHLCV 序列預測未來 K 線。

**建議設計**
- 放在 `research/kronos/` sandbox，不列入 production `requirements.txt`。
- 產生特徵：未來 N 根方向/波動/信心分數 → 只當 **filter**（例如 ML 信心 > 門檻才進場），不直接產生交易訊號。
- 用既有 walk-forward 驗證「加 filter 後 OOS Sharpe/DD 是否有增量」；沒有就丟棄。
- 依賴：Python 3.10+、torch、HuggingFace；與目前 Python 3.9 環境需另建 venv。

**驗收**
- 同一策略加/不加 filter 的 OOS 對照；增量為正且穩定才保留。

**成本**：約 3–5 天 + 模型推論資源。

---

### 建議 7（P1，維運）：排程、冪等、重試、告警

**可借鏡**
`docs/MEMORY.md` 的 cron 教訓：
- stage timeout、stagger、重複觸發清理、delivery owner 綁定。
- 資料源間歇性偽值（Yahoo 最後一根未結算）→ 以 timestamp 判斷前收，不用 `chartPreviousClose`。

**建議設計**
- `runner.py` 或 launchd/cron wrapper：
  - 交易日 08:40 啟動 paper/live；13:50 收盤檢查；14:30 產日報。
  - lock file + pid 檢查，避免重複啟動/重複下單。
  - 資料抓取 retry（指數退避）+ circuit breaker；失敗告警 Telegram。
- 每日 heartbeat：檢查 log rotation、磁碟、status.json 是否過期。
- 每週檢查：策略/參數版本、資料品質趨勢。

**驗收**
- 同一天重跑 runner 不會重複下單/重複報告。
- 斷線 3 次觸發告警；status 過期 60 秒顯示紅燈。

**成本**：約 1–2 天。

---

### 建議 8（P2，流程）：把「策略知識庫」變成可測試資產

**可借鏡**
`knowledge/trading/README.md` 的命名慣例：一策略一檔，固定章節
「核心定義 → 底層邏輯 → 執行條件 → 風控限制 → 實務檢查清單」。

**建議**
- 本專案新增 `docs/strategies/<name>.md`，每個策略文件包含：
  假設、進出場規則、參數、失效條件、回測/ WF 結果、與其他策略相關性。
- 策略程式與文件一對一；新增策略時同步寫測試與 WF 比較。
- 讓「策略討論」与「程式實作」不分家，降低未來接手成本。

**成本**：持續，每次新策略 0.5 天。

---

## 3. 不建議照搬的部分

| 項目 | 原因 |
|---|---|
| MarketView 5 大頁、模擬護照、遊戲化 | 產品化 scope creep；本專案目標是交易執行與風控 |
| 全 LLM 生成報告 | 成本、延遲、不穩定；先用模板＋規則，AI 只做可選摘要 |
| Kronos 直接進 live | 重依賴、無 OOS 增量證明；先當研究 sandbox |
| OpenClaw 多 agent / gateway / cron 複雜度 | 單機 Python 排程足夠；需要時再用 launchd |
| yfinance 當台股即時主源 | 延遲/限流；有 Shioaji 就用 Shioaji，TWSE 只當每日 context |
| MarketView 的「先設計完美再實作」 | 該專案連續數週 0 推進；本專案應小步交付、每步可驗收 |

---

## 4. 建議落地順序（對齊目前 roadmap）

### 帳號開通前（現在）
1. **建議 3**：dashboard 抽 `api.js` + Guard（低風險、立即改善可維護性）。
2. **建議 2 的模板設計**：先用 replay/backtest 資料設計日報格式（不依赖真實行情）。
3. **建議 7 的 runner skeleton**：先做 dry-run + lock file，不接真單。

### 帳號開通後
4. **建議 1**：資料品質層（接 Shioaji 真實資料前必備）。
5. **建議 2**：日報 + 報告索引 + dashboard 報告分頁。
6. **建議 4**：市場情境 + screener（可與日報一起）。
7. **建議 5**：Market Profile / VWAP 策略研究。
8. **建議 6**：Kronos 研究 sandbox（有增量才留）。

---

## 5. 盤點結論

OpenClaw 累積的價值可以濃縮成三句話：

1. **資料要先可信**：pipeline 的品質分數、缺值標註、多源回退，是我們接真實行情前最該補的一層。
2. **報告是交易的鏡子**：日報/週報 + 報告索引 + dashboard，能把「決策、執行、結果」串起來，比再多指標都實用。
3. **UI 要解耦**：MarketView 的 data-source/Guard/卡片化是對的方向，但只取工程模式，不要取產品野心。

> 本次只讀取 archive，未修改任何 OpenClaw 檔案。
