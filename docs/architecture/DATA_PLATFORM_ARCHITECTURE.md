# 資料流、策略需求與監控架構

> 日期：2026-11-13 ｜ 狀態：架構提案（尚未大規模重構）
> 相關：[C4 架構圖](C4_ARCHITECTURE.md) ｜ [TradingView 架構參考](../research/STREAM_MONITOR_ARCHITECTURE.md) ｜ [Code Review](CODE_REVIEW.md)

---

> **C4 圖**：系統情境、現況 containers、回測/paper 動態流程、目標 containers 見 [`C4_ARCHITECTURE.md`](C4_ARCHITECTURE.md)。

## 1. 現況與問題

目前程式可以跑，但資料流是「各層直接互相抓」：

```text
DataFeed ──► BacktestEngine ──► Strategy ──► indicators（策略內自行計算）
Shioaji ──► BarAggregator ──► LiveEngine ──► Strategy
LiveEngine ──► status.json ──► Dashboard
Dashboard ──► SQLite（直接查表）
```

問題：

1. **策略沒有宣告資料需求**：策略直接假設有 5 分 K、ATR、VP；資料源不支援時只能執行期失敗。
2. **特徵計算散落在策略內**：ATR、VP、POC/VAH/VAL、opening range 各自实作，無法重用與統一更新。
3. **即時與回測语义不同**：回測一次載入 DataFrame；live 是 tick → aggregator；兩套 execution 邏輯。
4. **監控與交易耦合**：`LiveEngine._write_status` 同時決定交易狀態、帳務、設定、品質、UI schema。
5. **Dashboard 與 DB schema 耦合**：API 直接寫 SQL，UI 直接知道 table/欄位。
6. **hardcode**：`make_feed` if/elif、strategy registry 直接 import、probe 內建 2330、quality 門檻散落。
7. **沒有 VCS/CI/lint**：沒有 git baseline，無法 code review diff、無法自動檢查。

---

## 2. 目標分層

```text
[Sources]
  Shioaji / CSV / Replay / Synthetic
        │  normalize
        ▼
[Market Data Hub]
  ├─ FeedSupervisor       連線、重連、訂閱、backpressure
  ├─ TimeframeService     1m base → 5/15/30/60/D
  ├─ FeatureStore         ATR/RSI/KD/MACD/VWAP/VP/MP/OR/regime…
  ├─ QualityMonitor       raw + feature freshness
  └─ MarketView           唯讀、依需求裁切的特徵視圖
        │
        ▼
[Strategy Context]  strategy 只讀 MarketView，不碰 feed/DB/UI
        │
        ▼
[Execution Kernel]  共用 entry/exit/stop/target/session 邏輯
  ├─ BacktestAdapter
  └─ LiveAdapter
        │
        ▼
[Monitoring / Reporting]
  MonitorSnapshotBuilder → status.json / dashboard API / daily report
```

### 2.1 核心契約（建議）

| 契約 | 責任 |
|---|---|
| `MarketEvent` | Tick / Quote / Trade / Bar / Meta 的統一事件 |
| `DataRequirement` | 策略需要的 data kinds / timeframes / features / warmup |
| `StrategySpec` | name / family / direction / requirement / implemented |
| `DataHub` | 依 requirement 準備資料，缺少能力時 fail fast |
| `FeatureProvider` | 單一特徵的更新與 snapshot；依賴 data kinds |
| `MarketView` | 策略唯讀介面：`bar(symbol, tf)`, `feature(...)`, `latest_tick(...)` |
| `ExecutionKernel` | 與 backtest/live 無關的訊號→風控→下單→平倉流程 |
| `MonitorSnapshot` | 交易狀態、品質、特徵新鮮度、部位、錯誤的固定 schema |

### 2.2 資料源能力 registry

目前 source 能力（`data/requirements.py` 已建）：

| Source | Bars | Ticks | Quotes | Depth | Volume | Contract meta |
|---|---:|---:|---:|---:|---:|---:|
| csv | ✅ | ❌ | ❌ | ❌ | ✅ | ❌ |
| synthetic | ✅ | ❌ | ❌ | ❌ | ✅ | ❌ |
| replay | ✅ | ✅ | ✅ | ❌ | ✅ | ❌ |
| shioaji | ✅ | ✅ | ✅ | ⚠️ 只有 bid/ask，非完整深度 | ✅ | ✅ |

> 原則：策略宣告需求 → `DataHub` 驗證 → 不足就拒絕啟動，而不是執行中才 `KeyError`。

---

## 3. 策略資料需求矩陣

### 3.1 已實作

| 策略 | 資料 | 週期 | 特徵 | 暖機 | 備註 |
|---|---|---|---|---|---|
| `ma_cross` | bars, volume | 5/15 | ATR | 35 | 趨勢 |
| `mean_reversion` | bars, volume | 5/15 | ATR, Bollinger | 35 | 均值回歸 |
| `pbd_inspired` | bars, volume | 15 | ATR, Volume Profile, Market Profile | 60 | 需要每週 VP |
| `market_profile_80` | bars, volume | 5/30 | ATR, VP, prior-day levels | 80 | 前日 VA + 30 分確認 |
| `opening_range_breakout` | bars | 5 | ATR, opening range | 30 | 需 08:45–09:15 OR |
| `range_reversal` | bars | 5 | ATR, prior-day levels, OR | 30 | 趨勢日過濾 |

### 3.2 研究/尚未實作

| 策略 | 資料 | 週期 | 特徵 | 額外需求 |
|---|---|---|---|---|
| 通道/開盤突破 | bars, volume | 5/15/60 | ATR, channel, OR | 開盤區間、成交量 |
| RSI/KD/MACD | bars | 5/15/30 | RSI, KD, MACD, ATR | 多指標暖機 |
| Market Profile 80%（已實作） | bars, volume | 5/30 | VP, prior-day levels | 前日 TPO/VA |
| VWAP / VP / Footprint | ticks, quotes, volume | 1/5 | VWAP, VP, order_flow | tick aggressor、bid/ask |
| Footprint / order flow | ticks, quotes, depth | 1/5 | footprint, order_flow | 完整委託簿深度較佳 |
| 期現套利 | futures bars, underlying bars, contract meta, cross-asset | 1/5 | basis, correlation | 同步時鐘、除權息、換月 |
| 配對交易 | bars, cross-asset | 5/15 | correlation | 多標的同步、借券/放空成本 |
| 多時間框架/制度 | bars | 5/15/60/D | ATR, trend_regime, breadth | 日線/週線、類股/大盤 breadth |
| 做空 | bars, ticks | 5/15 | ATR, VWAP | 放空保證金、漲跌停、借券（若現貨） |
| Kronos | bars | 1/5/15 | ml_kronos | 模型 artifact、序列預處理 |
| XGBoost | bars | 5/15 | ATR, RSI, MACD, ml_xgboost | 特徵/標籤管線、OOS |

> 這些 metadata 已放進 `src/tw_futures/data/requirements.py`；下一步是讓 `DataHub` 真正依此驗證。

---

## 4. 解耦規則（Decoupling）

### 4.1 Streaming 不碰指標

- Streaming 層只產生 `MarketEvent`、維持連線、處理重連與 backpressure。
- 不在 streaming callback 內計算 RSI/VP/Footprint。
- 指標由 `FeatureStore` 訂閱事件後獨立更新，互不阻塞。

### 4.2 指標不碰 UI / 策略

- `FeatureProvider` 只回傳特徵 snapshot。
- 不 import `dashboard`、`storage`、`cli`。
- 策略不直接 new indicator；透過 `MarketView.feature(...)`。

### 4.3 監控只觀察，不交易

- `QualityMonitor` 訂閱 raw events 與 feature freshness。
- 只輸出 `QualityState` / `MonitorSnapshot`。
- 不呼叫 broker、不修改 strategy state。

### 4.4 Dashboard 只讀 snapshot

- UI 不直接查 SQLite、不 import engine/config。
- `MonitorSnapshotBuilder` 產生固定 JSON schema；dashboard 只 render。
- 好處：UI 可以換成 WebSocket/SSE 或靜態報告，不需改交易層。

### 4.5 不硬編碼

| 目前 hardcode | 目標 |
|---|---|
| `make_feed` if/elif | source registry（entry point / mapping） |
| strategy registry imports | strategy plugin registry + spec metadata |
| `probe` 內建 2330 | 參數化 |
| timeframe 假設 | `DataRequirement.timeframes` |
| indicator 參數散落 | feature config / params schema |
| dashboard table/欄位 | API schema / snapshot DTO |
| symbols | config only |

---

## 5. 重構階段

| Phase | 內容 | 驗收 |
|---|---|---|
| 0 | 建 spec/capability registry（本次已做 `data/requirements.py`） | 所有策略有 spec；source 能力可查 |
| 1 | 抽出 `MarketEvent` / `FeatureProvider` / `MarketView` 介面 | 不改行為，測試通過 |
| 2 | 建 `FeatureStore`，把 ATR/RSI/VP/VWAP 從策略移出 | 同一特徵只有一份实作 |
| 3 | ~~抽出 `ExecutionKernel`，backtest/live 共用 entry/exit~~ ✅（2026-11-13） | 同一策略兩邊結果一致；見 [`EXECUTION_KERNEL.md`](EXECUTION_KERNEL.md) |
| 4 | 抽出 `MonitorSnapshotBuilder`，dashboard 只讀 snapshot | dashboard 不再直接 SQL |
| 5 | Feed registry + capability validation + reconnect/backfill | 缺能力 fail fast；stale 可補 |
| 6 | 加 lint/type check/CI/git baseline | `ruff`/`mypy`/pytest 自動跑 |

---

## 6. 與即時品質監控的結合

- `StreamQualityMonitor` 只監控 raw stream（tick/bar/quote）。
- `FeatureFreshnessMonitor` 監控每個 feature 的 last_update / stale。
- `StrategyDataGuard` 在 strategy 執行前檢查：
  - required feature 是否存在
  - feature 是否 stale
  - multi-timeframe 是否同步
  - cross-asset 是否對齊
- 任一 critical → 禁止新進場；既有部位停損/停利照常。
- MonitorSnapshot 同時輸出 raw quality + feature freshness。

---

## 7. 結論

**先架構化、再重構、最後才加策略。**  
目前最值得先做的是 Phase 1–2（事件/特徵層），因為它同時解決：

- 策略硬編碼資料假設
- 指標重複实作
- 監控與交易耦合
- 未來 tick/Footprint/多時間框架的擴充
