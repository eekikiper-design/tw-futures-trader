# 功能架構（Functional Architecture）

> 版本：v0.1 草案（2026-12-11）｜狀態：**設計文件，尚未實作**
> 定位：本文件回答「**系統該有哪些功能、每項功能誰負責、一個交易週期怎麼跑完**」。
> 技術容器圖見 [C4_ARCHITECTURE.md](C4_ARCHITECTURE.md)（C4 context / container / dynamic）；本文件不重複技術分解，只談**功能、職責、流程、邊界**。
> 程式碼對應（功能 → 檔案:行號 → 覆蓋度）、雙管線現況、精簡方案見 [CODE_MAP.md](CODE_MAP.md)。
> 相關：[PROJECT_MAP.md](PROJECT_MAP.md)（端到端分層）、[MANAGEMENT_PLAN.md](../plan/MANAGEMENT_PLAN.md)（人的視角）、[WINDOWS_MIGRATION.md](WINDOWS_MIGRATION.md)（平台遷移）

> **2026-12-18 執行邊界**：下列原則是目標，不代表現有 PAPER 或 LIVE 已實作。未知委託／成交狀態先停送並對帳；未驗證前不自動補單或平倉。首筆實盤仍需人工另行核准與值守。見[實盤驗收計畫](../plan/SPREAD_LIVE_READINESS_2026-12-18.md)。

---

## 0. 設計原則（先立憲，再畫圖）

| # | 原則 | 為什麼 | 對應的硬約束 |
|---|---|---|---|
| P1 | **錢與單只走確定性層** | LLM 輸出不穩定、不可重放、無法保證延遲；一個幻覺就是真虧損 | 下單 API 只被 `engine/` 呼叫；AI 進程不得 import `broker` |
| P2 | **沒有 AI，交易仍能跑完一整輪** | AI 是增強，不是依賴；AI 掛掉不能讓部位卡住 | 交易核心不得呼叫 LLM／不得等 AI 回覆 |
| P3 | **AI 可以「說」與「改」，不能「按」** | AI 的價值在觀察、對帳、維護、研究；按下單鍵由程式與人持有 | AI 只能寫 `reports/agent`、開 PR；不能寫 `config/`、不能送單 |
| P4 | **單一 writer、單一真相** | 兩套 position（引擎 SQLite vs 腳本 `position.json`）是現況最大的一致性風險 | 每個狀態檔只有一個進程可寫，其餘唯讀 |
| P5 | **每個決策可稽核** | 「為什麼進場」比「有沒有進場」重要；事後檢討與法律責任 | 任何 signal / veto / order / fill 都進 journal，帶 `cycle_id` |
| P6 | **失效要往安全側倒（fail-safe / fail-closed）** | 不確定時：不開新倉、不平倉、不停機；只有「已知危險」才強制平倉 | 見 §7 升級階梯 |
| P7 | **人只做機器不能做的事** | 授權、資金、策略取捨、異常裁決——這些無法自動化也不該自動化 | 見 §3.4 人的最小職責 |
| P8 | **無人值守優先（unattended-first）** | 開盤時段人在上班或睡覺；任何「等人」的節點都等於「沒有這個節點」 | 流程中不得有阻塞式的人工確認；見 §13 |
| P9 | **防線要有層級，且每層都能獨立煞車** | 停損（毫秒）→ AI（秒~分）→ 人（小時~日）；上層失效時下層仍能運作 | 見 §13.2 三層防線 |

---

## 1. 一頁總圖

```mermaid
flowchart TB
    subgraph L3["L3 人（Commander）"]
        H1["授權上線 / 資金 / 風險參數"]
        H2["異常裁決 / 停線決定"]
        H3["每日驗收 / 每月覆核"]
    end

    subgraph L2["L2 AI 監管（Supervisory）— 無下單權、無憑證"]
        A1["監看 / 對帳 / 診斷"]
        A2["報告 / 視覺化 / 與人對話"]
        A3["維護程式（提 PR）/ 策略研究"]
    end

    subgraph L1["L1 交易核心（Deterministic Core）— 24/7 常駐，無 AI 也能跑完整輪"]
        direction LR
        C1["行情接入"]
        C2["正規化 / 品質"]
        C3["指標 / 價差"]
        C4["策略訊號"]
        C5["風控閘門"]
        C6["下單 / 成交確認"]
        C7["部位 / 損益 / journal"]
        C1 --> C2 --> C3 --> C4 --> C5 --> C6 --> C7
    end

    subgraph EXT["外部系統"]
        E1["券商 / 交易所 API"]
        E2["Telegram"]
        E3["檔案系統（狀態 / 日誌 / 報告）"]
    end

    H1 -->|"批准參數與策略"| C4
    H2 -->|"KILL_SWITCH 檔案"| C5
    L1 -->|"status / signal / journal（唯讀）"| L2
    L2 -->|"S0–S3 訊息 / 建議"| L3
    A3 -->|"PR，需人 review"| L3
    E1 -->|"行情"| C1
    C6 -->|"委託 / 回報"| E1
    C7 -->|"寫入"| E3
    A1 -->|"讀取"| E3
    L2 -->|"通知"| E2
```

**一句話**：**L1 負責把錢賺到手或虧掉；L2 負責讓你看懂並修好它；L3 負責決定要不要繼續。**

**注意方向**：訊號只往下（L3→L1 只有「參數與批准」），資料只往上（L1→L2 唯讀），訊息只往人（L2→L3）。圖上沒有「L2 → 券商」的箭頭，因為**架構上不存在這條路**。

---

## 2. 功能域分解（F1–F10）

> 「現況」欄位對應本 repo 既有模組；「缺口」見 §10。

```mermaid
flowchart TB
    subgraph F1["F1 市場資訊"]
        F1a["行情接入<br/>TXF / TWN / FX"]
        F1b["正規化與品質<br/>stale / gap / 凍結"]
        F1c["商品主檔<br/>契約規格 / 乘數 / 到期"]
    end
    subgraph F2["F2 策略與指標"]
        F2a["指標計算<br/>價差 / Z / ATR / 匯率加權"]
        F2b["訊號產生<br/>進場 / 出場 / 停損"]
        F2c["參數集<br/>版本化 + 可重放"]
    end
    subgraph F3["F3 執行"]
        F3a["風控閘門<br/>口數 / 保證金 / 時段"]
        F3b["下單路由<br/>限價 IOC"]
        F3c["成交確認<br/>ack / 部分成交 / 拒單"]
        F3d["部位與帳務<br/>reconcile"]
    end
    subgraph F4["F4 保護"]
        F4a["Kill Switch"]
        F4b["單日虧損上限"]
        F4c["急停後處置<br/>平倉 / 停機"]
    end
    subgraph F5["F5 觀測"]
        F5a["交易所日誌<br/>journal"]
        F5b["心跳與狀態<br/>status / signal"]
        F5c["健康檢查<br/>watchdog / data steward"]
    end
    subgraph F6["F6 通訊"]
        F6a["通知推播<br/>Telegram"]
        F6b["雙向對話<br/>inbox / outbox"]
        F6c["分級與 SLA<br/>S0–S3"]
    end
    subgraph F7["F7 研究"]
        F7a["回測 / Walk-forward"]
        F7b["穩健性<br/>PBO / 蒙地卡羅"]
        F7c["研究治理<br/>Red Team / 決策紀錄"]
    end
    subgraph F8["F8 呈現"]
        F8a["即時 K 線與指標"]
        F8b["24/7 面板<br/>帳務 + 商品"]
        F8c["日/週/月報表"]
    end
    subgraph F9["F9 憑證與安全"]
        F9a["API Key 管理"]
        F9b["CA 憑證"]
        F9c["實盤三道鎖"]
    end
    subgraph F10["F10 排程與平台"]
        F10a["常駐與重啟"]
        F10b["時區 / 交易日曆"]
        F10c["備份與還原"]
    end

    F1 --> F2 --> F3 --> F5
    F4 --> F3
    F3 --> F6
    F5 --> F6
    F5 --> F8
    F7 --> F2
    F9 --> F3
    F10 --> F1
    F10 --> F5
```

| 功能域 | 子功能 | 現況（本 repo 已有） | 主要缺口 |
|---|---|---|---|
| **F1 市場資訊** | 行情接入、正規化、品質、商品主檔 | `data/shioaji_feed.py`、`data/sgx_twn.py`、`data/aggregator.py`、`stream_quality.py`、`data/requirements.py`、`contracts.py`、`monitor/quote_source.py`（`QuoteSource`） | TWN 真實報價已接 MDC（日盤已重開）；`QuoteSource` 抽象已實作（`ShioajiMdcQuoteSource`）；`KgiQuoteSource` 待接 |
| **F2 策略與指標** | 指標、訊號、參數集 | `features/*`、`strategy/*`（7 家族）、`strategy/indicators.py`、`monitor/signal.py`（`compute_spread`/`decide_signal`） | 價差 Z 邏輯已抽到 `monitor/signal.py`（純函數 + 單元測試），未進 `strategy/` 介面；參數集未版本化 |
| **F3 執行** | 風控、下單、成交確認、帳務 | `risk/manager.py`、`broker/shioaji.py`、`broker/paper.py`、`broker/ledger.py`、`execution/*`、`engine/live.py`（含 `_reconcile_account`） | **兩套 position**（引擎 SQLite vs `data/sgx/position.json`）；部分成交/改單處理薄 |
| **F4 保護** | Kill switch、日虧上限、急停處置 | `execution/kill_switch.py`、`risk/manager.py`、`engine/live.py` | 停機訊號在 Windows 不會觸發平倉（見 WINDOWS_MIGRATION §3.2） |
| **F5 觀測** | journal、心跳、健康檢查 | `storage.py`、`monitoring/snapshot.py`、`ops/read_model.py`、`watchdog*.py`、`data_steward.py` | 沒有「交易週期」概念（cycle_id）；健康檢查各自為政 |
| **F6 通訊** | 推播、雙向、分級 | `notify.py`、`telegram_bot.py`（inbox/outbox jsonl）、`daily_summary.py` | 訊息沒有分級/SLA；AI 回覆是 10 分鐘輪詢 |
| **F7 研究** | 回測、穩健性、治理 | `engine/backtest.py`、`walkforward.py`、`multi_walkforward.py`、`research/*`、`docs/research/agent/*` | 研究結果未回寫成「可上線的參數集」 |
| **F8 呈現** | K 線、24/7 面板、報表 | `dashboard.py` + `web/dashboard.html`、`chart_spread.py`、`chart_live.py`、`reporting.py` | 面板非常駐服務；無多帳戶/多商品總覽；無歷史留存 |
| **F9 憑證與安全** | Key、CA、三道鎖 | `.env` + `config.py`（env 展開）、`broker/shioaji.py:activate_ca`、`cli.py` 三道鎖 | Windows 檔案權限；憑證輪替流程 |
| **F10 排程與平台** | 常駐、時區、備份 | 4 個 launchd plist（macOS）、`runner.py` 鎖 | 無跨平台排程；時區靠主機；備份未自動化 |

### 2.1 對照你列的 7 點需求

| 你的重點 | 落在哪個功能域 | 誰負責 | 狀態 |
|---|---|---|---|
| 1. 即時監控兩市、比對策略、API 下單、交易紀錄 | F1+F2+F3+F5 | L1 | 有骨架；TWN 報價與部位一致性待補 |
| 2. 監控程式是否按計畫、回報訊號/交易/成果、Telegram | F5+F6 | L1 產出、L2 彙整 | 有；缺分級與 SLA |
| 3. 研究、優化、回測、上線後調整 | F7+F2 | L2 研究、L3 批准 | 有（7 家族 + WF）；缺「研究→參數集→上線」流程 |
| 4. 開盤到收盤自動循環（監測/通知/下單/賣出/損益/下一輪） | F1–F5 | L1 | 部分（`monitor_spread` 有隱含狀態機，未顯式化） |
| 5. AI 監看、修正程式、溝通、報表與 24/7 K 線 | F8+F6+F7+§8 | L2 | 有零件（supervise/report/dashboard），缺編排 |
| 6. 人只需看訊息、確認穩定與績效 | L3 | 人 | 有摘要與對話通道；缺「人的最小職責」定義 |
| 7. 其他（商品資訊、分析、量化、通訊、憑證、交易介面） | F1/F7/F6/F9/F10 | 各層 | 見 §10 |

---

## 3. 責任分層（本文件的核心）

### 3.1 三層定義

```mermaid
flowchart LR
    subgraph L1["L1 交易核心（Deterministic）"]
        direction TB
        core1["行情 → 指標 → 訊號"]
        core2["風控閘門"]
        core3["下單 / 成交確認"]
        core4["部位 / 損益 / journal"]
        core5["Kill Switch"]
    end
    subgraph L2["L2 AI 監管（Supervisory）"]
        direction TB
        ai1["監看 / 對帳 / 診斷"]
        ai2["報告 / 視覺化"]
        ai3["與人對話"]
        ai4["維護程式（PR）"]
        ai5["研究策略"]
    end
    subgraph L3["L3 人（Commander）"]
        direction TB
        h1["授權上線 / 資金"]
        h2["風險參數"]
        h3["異常裁決"]
        h4["驗收績效"]
    end

    L3 -->|"批准參數 / 策略 / 上線"| L1
    L1 -->|"status / signal / journal（唯讀）"| L2
    L2 -->|"S0–S3 訊息 / 建議 / PR"| L3
    L3 -->|"KILL_SWITCH（唯一直接介面）"| L1
```

| 層 | 名稱 | 必須做到 | 絕對不可做 | 失敗時的行為 |
|---|---|---|---|---|
| **L1** | 交易核心 | 24/7 常駐、可重放、每次決策落 journal、風控先於下單 | 呼叫 LLM、等待 AI 回覆、依「訊息」決定交易 | **安全側**：不確定 → 不開新倉；危險 → 平倉並停機 |
| **L2** | AI 監管 | 監看執行品質、對帳、診斷、出報告、維護程式、研究 | 送單、改 `config/`、改 `src/` 執行中版本、讀憑證、改口數 | **靜默降級**：AI 掛掉只影響「解釋與維護」，不影響交易 |
| **L3** | 人 | 授權、設風險上限、異常裁決、驗收 | 手動下單（除券商平台）、繞過風控改參數 | **最後防線**：KILL_SWITCH 檔案 |

### 3.2 權限矩陣（誰能碰什麼）

| 能力 | L1 核心 | L2 AI | L3 人 | 保證機制 |
|---|:---:|:---:|:---:|---|
| 讀行情 | ✅ | ✅（唯讀延遲容忍） | ✅ | — |
| 讀交易狀態 | ✅ 寫 | ✅ 唯讀 | ✅ 唯讀 | 檔案權限＋單一 writer |
| **送單／改單／取消** | ✅ **唯一** | ❌ | ❌ | `broker` 只被 `engine/` 匯入；lint 檢查 |
| 讀 API Key / CA | ✅ | ❌ | ✅（管理） | 金鑰只從 `.env` 載入；AI 進程不載入 |
| 改 `config/*.yaml` | ❌（只讀） | ❌（只能提 PR） | ✅ | 人審 + `project_config` 驗證 |
| 改 `src/` | ❌ | ❌（只能提 PR） | ✅ | PR + CI + review |
| 停機（Kill Switch） | ✅ 自動 | ⚠️ 只能「建議」 | ✅ **直接** | 檔案存在即生效 |
| 啟動 / 重啟 runner | ⚠️ 排程器 | ❌ | ✅ | 工作排程器 + RunnerLock |
| 發訊息給人 | ✅（事件通知） | ✅（彙整/解釋） | — | 訊息分級 §6 |
| 調整口數/風險參數 | ❌ | ❌ | ✅ | `RiskManager` 讀 config |

### 3.3 六條硬約束（寫成「跑不過就擋」）

> 依 `.dsh/skills/hard-constraints` 的精神：不要靠「記得」，要靠「不可能通過」。

| # | 約束 | 檢查方式（CI / pre-commit） |
|---|---|---|
| H1 | 真正送單只有一個出口：`engine/kernel.py`（現況 `execution/router.py` + `officer.py` 是第二條路徑，只有測試在用，待收斂） | `scripts/check_layering.py`：掃 `broker.*(send_order|place_order)` 的呼叫點，只允許 kernel |
| H2 | AI 相關程式（`agent/**`、`scripts/supervise_*`）不得 import `broker`、不得讀 `SJ_*` | 同上 + grep `.env` 變數名 |
| H3 | 交易核心路徑不得出現 `openai` / `anthropic` / `llm` 等 import | CI grep |
| H4 | 進場必經 `RiskManager.screen_entry()`，回傳 `approved=False` 不得送單 | 既有 `engine/kernel.py` 結構 + 單元測試 |
| H5 | 每個 cycle 必須有 `cycle_id`，且 journal 中 signal→order→fill→trade 可串 | `scripts/validate_cycles.py`（待建） |
| H6 | 實盤需三道鎖同時成立 | `cli.py:262` 既有檢查 + 啟動時寫 log |

### 3.4 人的角色：政策與覆核（不是流程節點）

**交易流程裡沒有任何一步需要人即時回應。** 人只在三個時間尺度上出現：

| 時間尺度 | 人的工作 | 是否阻塞交易 | 頻率 |
|---|---|:---:|---|
| **事前** | 核准策略、風險上限、資金、參數集、憑證 | ✅（一次性） | 每次上線 |
| **事中** | 可選介入（建 `KILL_SWITCH`、打電話給券商） | ❌ 不阻塞 | 幾乎不需要 |
| **事後** | 看每日摘要、對帳、績效、事故檢討 | ❌ 不阻塞 | 每日 10 分鐘 |

| 頻率 | 動作 | 通過標準 | 沒做的後果 |
|---|---|---|---|
| 每日 08:00 | 看 S2 摘要（昨晚發生了什麼、今天能不能交易） | 1 分鐘內可判斷「正常/異常」 | 異常延後一天發現 |
| 每週 | 看績效 vs 回測（偏差 > 閾值 → 停線檢查） | 偏差在容許帶內 | 策略失效仍繼續虧 |
| 每月 | 覆核風險參數、憑證到期、備份還原演練 | 全部通過 | 到期日當天無法交易 |
| 每次上線 | 批准參數集與版本（tag） | 有回滾點 | 無法回退 |
| 事故後 | 覆核 AI 與系統的自動處置是否正確 | 處置符合 SOP | 同類事故重演 |

> **不在表上的事，都不該等人。** 訊號、下單、平倉、停損、通知、降級、恢復、對帳——全部自動。
> 若某個流程寫了「等主管確認」，那就是設計錯誤，應改寫成「預設動作 + 事後覆核」。

---

## 4. 端到端流程：從商品資訊監測到交易完成

### 4.1 主流程（含 AI 監看窗）

```mermaid
flowchart TD
    S0(["開盤前<br/>設定/憑證/資料檢查"]) --> S1["啟動交易核心<br/>取得 RunnerLock"]
    S1 --> S2["訂閱行情<br/>TXF + TWN + FX"]
    S2 --> S3{"資料品質<br/>OK?"}
    S3 -->|"否"| D1["DEGRADED<br/>禁止新倉<br/>通知人（S1）"]
    D1 --> S2
    S3 -->|"是"| S4["每分鐘計算<br/>價差 / Z / 指標"]
    S4 --> S5{"Z 絕對值 ≥ 2.0<br/>預警帶?"}
    S5 -->|"否"| S4
    S5 -->|"是"| W1["發出 WATCH_ON<br/>通知 AI 開始監看<br/>通知人（S1）"]
    W1 --> S6{"Z 絕對值 ≥ 2.5<br/>進場門檻?"}
    S6 -->|"否"| S7{"離開預警帶<br/>Z 絕對值 ≤ 1.5?"}
    S7 -->|"是"| W2["發出 WATCH_OFF<br/>AI 結束監看"]
    W2 --> S4
    S7 -->|"否"| S6
    S6 -->|"是"| S8["產生進場訊號<br/>方向 / 價格 / 停損"]
    S8 --> S9{"風控閘門<br/>approved?"}
    S9 -->|"否 veto"| V1["記錄 veto 原因<br/>通知人（S1）"]
    V1 --> S4
    S9 -->|"是"| S10["送出限價 IOC<br/>記錄 order"]
    S10 --> S11{"成交確認<br/>ack + fill?"}
    S11 -->|"拒單/逾時"| R1["重試或放棄<br/>記錄 reason"]
    R1 --> S4
    S11 -->|"部分成交"| P1["記錄部分成交<br/>剩餘量處理"]
    P1 --> S12
    S11 -->|"全部成交"| S12["建立部位<br/>寫 position + journal"]
    S12 --> S13["持倉監控<br/>每 tick 檢查停損/停利"]
    S13 --> S14{"出場條件<br/>回歸 / 停損 / 收盤?"}
    S14 -->|"否"| S13
    S14 -->|"是"| S15["平倉下單"]
    S15 --> S16{"平倉成交?"}
    S16 -->|"否"| S15
    S16 -->|"是"| S17["計算損益 / 寫 trade<br/>cycle 結束"]
    S17 --> S18["通知人本輪結果<br/>AI 對帳"]
    S18 --> S4
```

### 4.2 交易週期狀態機（顯式化，取代目前的隱含狀態）

```mermaid
stateDiagram-v2
    [*] --> IDLE
    IDLE --> WATCH: "Z 絕對值 ≥ 2.0（L1 自動）"
    WATCH --> IDLE: "Z 絕對值 ≤ 1.5 或逾時（L1 自動）"
    WATCH --> ARMED: "Z 絕對值 ≥ 2.5（L1 自動）"
    ARMED --> BLOCKED: "風控 veto / 品質 critical（L1 自動）"
    BLOCKED --> IDLE: "解除（L1 自動）"
    ARMED --> ENTERING: "送單（L1 自動）"
    ENTERING --> IN_POSITION: "成交確認（L1 自動）"
    ENTERING --> ARMED: "拒單 / 逾時（L1 自動）"
    IN_POSITION --> EXITING: "出場條件（L1 自動）"
    EXITING --> SETTLED: "平倉成交（L1 自動）"
    EXITING --> HALTED: "平倉失敗 3 次（L1 自動）"
    SETTLED --> IDLE: "寫入 trade（L1 自動）"
    IDLE --> HALTED: "KILL_SWITCH（人 / L1）"
    WATCH --> HALTED: "KILL_SWITCH（人 / L1）"
    IN_POSITION --> HALTED: "KILL_SWITCH / 風控爆表（L1）"
    HALTED --> RECONCILING: "重啟（人 / 排程器）"
    RECONCILING --> IDLE: "帳務對帳一致（L1）"
    RECONCILING --> HALTED: "對帳不一致（L1 停機等人）"
    HALTED --> [*]
```

| 狀態 | 意義 | 允許新倉 | 允許平倉 | 誰能離開此狀態 |
|---|---|:---:|:---:|---|
| `IDLE` | 等待訊號 | ✅ | — | L1 |
| `WATCH` | 預警窗，AI 監看中 | ❌ | — | L1（自動）/ 人（停機） |
| `ARMED` | 已達門檻，待風控 | ❌ | — | L1 |
| `BLOCKED` | 被風控擋下 | ❌ | ✅ | L1 |
| `ENTERING` | 送單中 | ❌ | — | L1 |
| `IN_POSITION` | 持倉 | ❌ | ✅ | L1 / 人（緊急） |
| `EXITING` | 平倉中 | ❌ | — | L1 |
| `SETTLED` | 已平倉待歸檔 | ❌ | — | L1 |
| `HALTED` | 停止交易 | ❌ | 僅緊急 | **人**（確認後重啟） |
| `RECONCILING` | 重啟後對帳 | ❌ | ❌ | L1（一致→IDLE） |

> ⚠️ 這張狀態機是**規格**，不是現況。目前 `monitor_spread.py` 把它壓在 `position.json` 的 `state: flat/long/short` + `pre_alert` 旗標裡，沒有 `BLOCKED` / `RECONCILING` / `HALTED`，也沒有區分「送單中」與「已成交」。

### 4.3 一輪完整時序

```mermaid
sequenceDiagram
    autonumber
    participant M as 市場(TXF/TWN/FX)
    participant C as L1 交易核心
    participant R as RiskManager
    participant B as 券商 API
    participant J as Journal
    participant A as L2 AI 監管
    participant H as L3 人

    M->>C: tick / 1 分 K
    C->>C: 正規化 + 品質檢查
    C->>C: 價差 / Z / 指標
    alt Z 絕對值 進入預警帶
        C->>A: WATCH_ON（signal.json + Telegram）
        A->>H: S1「已接近進場，開始監看」
    end
    alt Z 絕對值 達進場門檻
        C->>R: screen_entry(signal, snapshot)
        R-->>C: approved + qty
        C->>J: decision(approved, reason)
        C->>B: 限價 IOC 委託
        B-->>C: ack + fill（或 reject）
        C->>J: order / fill
        C->>C: 建立部位
        C->>A: 部位事件
        A->>H: S1「已進場：方向/價格/口數/停損」
    end
    loop 持倉期間
        M->>C: tick
        C->>C: 停損 / 停利 / 出場判斷
    end
    C->>B: 平倉委託
    B-->>C: fill
    C->>J: trade（含損益、出場原因、cycle_id）
    C->>A: 週期結束事件
    A->>A: 對帳（訊號 vs 成交 vs 回測期望）
    A->>H: S2「本輪結果 + 偏差說明」
    alt 偏差超過閾值
        A->>H: S0「執行偏離，建議停線檢查」
    end
```

### 4.4 判斷規則歸屬（誰決定什麼）

| 判斷 | 條件（例：價差策略） | 由誰決定 | 可否被覆寫 |
|---|---|---|---|
| 是否進入預警 | `Z 絕對值 ≥ 2.0` | L1 | ❌ |
| 是否進場 | `Z 絕對值 ≥ 2.5` + 方向 | L1 | ❌（AI 只能事後指出異常） |
| 口數 | 風險預算 ∩ 保證金容量 ∩ 單一標的上限 | L1（`RiskManager`） | ❌ |
| 是否可交易（時段/到期/漲跌停/保證金/margin call） | 多項 gate | L1 | ❌ |
| 停損價位 | 進場時固定（策略參數） | L1 | ❌（改參數需人批准） |
| 出場時機 | 回歸 `entry_Z ± 1.5` / `-3%` 安全網 / 收盤前 | L1 | ❌ |
| 是否停線 | 執行偏離、連續虧損、資料異常 | **L2 建議 → L3 決定**（緊急時 L1 自動停） | ✅ 人 |
| 是否加大口數 / 加碼 | — | **禁止（架構層）** | — |

### 4.5 策略生命週期（研究 → 上線 → 退役）

> 第 3 點「研究、優化、回測、上線後調整」的完整動線。每一個箭頭都有 gate，**沒有「直接上線」這條路**。

```mermaid
flowchart LR
    I["研究假設<br/>市場觀察 / 異常"] --> B["回測<br/>含成本、無前視"]
    B --> W["Walk-forward<br/>樣本外驗證"]
    W --> R["穩健性<br/>PBO / 蒙地卡羅 / 參數穩定"]
    R --> RT["Red Team 審查<br/>（獨立視角）"]
    RT -->|"否決"| I
    RT -->|"通過"| DEC["L3 決策：<br/>是否進 paper"]
    DEC -->|"不批准"| I
    DEC -->|"批准"| P["Paper 30 筆<br/>訊號須與回測一致"]
    P --> PG{"paper vs 回測<br/>偏差在容許帶?"}
    PG -->|"否"| I
    PG -->|"是"| MINI["小額實盤<br/>1 口、每週檢視"]
    MINI --> LIVE{"連續 3 個月<br/>Sharpe / MDD 達標?"}
    LIVE -->|"否"| DEC
    LIVE -->|"是"| FULL["正式運行<br/>參數集凍結 + tag"]
    FULL --> MON["持續監控<br/>偏離 → 停線檢查"]
    MON -->|"失效"| DEC
```

| Gate | 通過條件 | 誰決定 | 失敗時 |
|---|---|---|---|
| 回測 | 無前視、成本完整、有交易明細 | L2 自查 | 回研究 |
| Walk-forward | OOS 為正、參數穩定 | L2 | 回研究 |
| 穩健性 | PBO 低、極端情境不爆 | L2 | 回研究 |
| Red Team | 獨立審查無重大質疑 | L2（獨立角色） | 回研究 |
| 進 paper | 人批准（S3） | **L3** | 停在研究 |
| paper 對照 | 30 筆、方向與進出場與回測一致 | L2 | 回研究 |
| 小額實盤 | 人批准 + 三道鎖 | **L3** | 停在 paper |
| 正式運行 | 連續 3 個月達標 | **L3** | 回 paper |

> 這張圖同時定義「退役」：`MON → 停線檢查 → L3`。策略不會「自動消失」，只會回到決策點。
>
> **注意**：圖中的 L3 gate 全是**一次性授權**（上線、加資金、換策略），不是「每筆交易要人確認」。日常交易循環（§4.1）裡沒有人。

---

## 5. AI 監看協議（Watch Window Protocol）

你的第 4 點「接近指標通知 AI 啟動監看、遠離則結束」需要一個**明確契約**，否則 AI 會一直醒著或該醒時沒醒。

### 5.1 觸發條件

| 事件 | 條件 | 動作 |
|---|---|---|
| `WATCH_ON` | `Z 絕對值 ≥ 2.0`（預警帶，= 進場門檻 × 0.8） | 寫 `signal.json` 的 `pre_alert=true`；發 S1；喚醒 AI 監看 |
| `WATCH_REFRESH` | 每 5 分鐘仍在預警帶 | 更新 `watch.last_seen`；AI 續看 |
| `WATCH_OFF` | `Z 絕對值 ≤ 1.5`（回歸）或逾時 90 分鐘或收盤 | `pre_alert=false`；發 S2；AI 收工 |
| `WATCH_UPGRADE` | `Z 絕對值 ≥ 2.5` | 進入 `ARMED`；AI 切換到「執行監看」模式 |

### 5.2 AI 在監看窗內做什麼（只有三件事）

1. **觀察**：每分鐘讀 `spread_monitor.csv` / `signal.json`，記錄 Z 軌跡是否合理。
2. **比對**：訊號方向 vs 實際下單方向 vs 成交價滑價。
3. **通報**：異常才發 S0/S1；正常不吵人（避免 alert fatigue）。

> AI 在監看窗內**不得**：改口數、取消訂單、改停損、自行平倉、建議「現在進場」。

### 5.3 契約欄位（`reports/sgx/spread_signal.json` 擴充）

```json
{
  "cycle_id": "2026-12-11T22:31:00+08:00#1",
  "state": "WATCH",
  "pre_alert": true,
  "watch": {"on_at": "...", "last_seen": "...", "reason": "abs_z>=2.0", "ttl_min": 90},
  "z": 2.31, "spread": -0.0042,
  "quote": {"txf": 23150.0, "twn": 1899.25, "fx": 31.42, "sources": ["shioaji", "spf_mdc", "finmind"]},
  "quality": {"tick_age_sec": 3, "bars_ok": true},
  "heartbeat": "..."
}
```

---

## 6. 訊息架構（人只收該收的）

| 級別 | 名稱 | 例子 | 通道 | 時效 | 人的動作 | 誰發 |
|---|---|---|---|---|---|---|
| **S0** | 緊急 | 斷線 > 60s、margin call、平倉失敗、部位與帳務不一致、AI 偵測到執行偏離 | Telegram 立即（可選語音） | < 1 分鐘 | **知情**（系統已依 §13 自動處置，仍可介入） | L1 自動 / L2 升級 |
| **S1** | 行動 | 進場／出場訊號、WATCH_ON、拒單 | Telegram | < 1 分鐘 | **知會即可**（自動已執行，人只在想介入時動作） | L1 |
| **S2** | 回顧 | 每日摘要（08:00）、本輪損益、對帳偏差 | Telegram + dashboard | 每日 / 每輪結束 | 閱讀（建議） | L2 |
| **S3** | 決策 | 「paper 過關，是否進實盤」「策略失效，是否停線」 | Telegram + 報告 | 隨時 | **決策**（會阻擋下一步） | L2 |

**關鍵區別**：只有 **S3（事前授權）** 會停下來等人。S0 與 S1 **都不停**——S1 是「已經執行的交易」，S0 是「已經自動處置完的異常」；人收到的是結果與證據，不是待辦事項。這是 P8（無人值守）在訊息層的對應。

**反疲勞規則**：同一事件 10 分鐘內不重複推播（S0 例外）；S1 訊號超過 5 分鐘未成交即視為過期，不再重播。

---

## 7. 異常與升級階梯（fail-safe 的具體化）

> 本章描述「有人可以介入時」的升級路徑。**沒有人回應時**，系統依 §13.3 的預設動作自行處置——不需要等 §7 走完。

```mermaid
flowchart TD
    E["偵測到異常"] --> C1{"嚴重度?"}
    C1 -->|"可自動恢復"| R1["L1 重試 / 重訂閱<br/>（斷線、資料延遲）"]
    R1 --> OK{"恢復?"}
    OK -->|"是"| N["記錄 + S2"]
    OK -->|"否"| R2["L1 進入 DEGRADED<br/>禁止新倉"]
    C1 -->|"影響執行品質"| A1["L2 診斷<br/>讀 journal / log / status"]
    A1 --> A2{"能判定原因?"}
    A2 -->|"能"| A3["S1 建議 + 觀察紀錄"]
    A2 -->|"不能"| A4["S0 升級給人<br/>附證據包"]
    C1 -->|"危及資金"| K["L1 自動 HALTED<br/>（平倉 + 停機 + KillSwitch）"]
    K --> K1["S0 立即通知人"]
    R2 --> A1
    A4 --> H1["人裁決：續跑 / 停線 / 降口數"]
    H1 --> H2["改 config 需人批准 → 重啟"]
```

| 情境 | L1 自動行為 | L2 行為 | 人 |
|---|---|---|---|
| 行情延遲 15–60s | 標記 quality，禁新倉 | 觀察是否恢復，記錄 | 不需動作 |
| 行情斷線 > 60s | 重連（指數退避），仍不行 → HALTED 並平倉 | S0 + 診斷方向 | 決定是否重啟 |
| 拒單 / 未成交 | 重試 1 次 → 放棄並記錄 | 記滑價偏差 | 看 S2 |
| 部分成交 | 記錄剩餘量，依規則補或放棄 | 對帳 | 不需動作 |
| 部位與券商不一致 | 停止交易，S0 | 列出差異明細 | **必須**裁決 |
| 單日虧損達上限 | 平倉 + 當日停止 | S0 | 隔日決定是否續跑 |
| 程式當機 | 排程器重啟 → RECONCILING → 對帳 | 事後分析 crash | 看報告 |
| AI 誤報 / 亂建議 | 無影響（AI 無權限） | — | 校正 AI 提示/規則 |

---

## 8. AI 維護迴圈（AI 怎麼「修正交易程式」而不出事）

```mermaid
flowchart LR
    O["觀察<br/>journal / log / 對帳偏差"] --> I["開 issue<br/>（症狀 + 證據 + 重現步驟）"]
    I --> P["開分支 + PR<br/>（改 src/scripts/tests）"]
    P --> T["CI：pytest + ruff + mypy<br/>+ 分層檢查 H1–H3"]
    T -->|"失敗"| P
    T -->|"通過"| R["人 review<br/>（Lead 批准）"]
    R --> M["merge + tag"]
    M --> D["部署視窗<br/>（收盤後、有回滾點）"]
    D --> V["驗證：replay / paper 一輪"]
    V -->|"異常"| RB["回滾到前一 tag"]
    V -->|"正常"| O
```

**規則**：
- AI 只能動 `tests/`、`scripts/`、`docs/`、`src/` 的 **PR**；`config/*.yaml` 與 `.env` 永遠是人。
- 部署只在**非交易時段**；交易中改程式 = 禁止（要改就重啟，重啟走 `RECONCILING`）。
- 每個 PR 必須附「這個 bug 以後怎麼被擋住」（新增測試或 lint 規則）——對應 hard-constraints 的精神。

---

## 9. 24/7 節奏

**24 小時節奏（台北時間）**

> 24/7 的實質要求不是「一直開著」，而是「**任何時刻都有人或程式知道現在該不該交易**」。

| 時段 | L1 交易核心 | L2 AI 監管 | L3 人 | 產出 |
|---|---|---|---|---|
| 05:00–08:00 | 收工、當日結算、資料補齊 | 對帳、產出每日摘要 | — | journal、`reports/data_health` |
| 08:00–08:45 | 盤前檢查（憑證／資料／連線／runner lock） | 08:00 摘要推播、08:05 更新 K 線頁 | **08:00 看摘要 20 分鐘** | `doctor` 綠燈、dashboard |
| 08:45–13:45 | 日盤監控（**目前暫停**，待 TWN 真實報價） | 每小時執行監督 | — | `spread_monitor.csv` |
| 13:45–14:00 | 收盤前強制平倉、當日損益結算 | 13:50 對帳 + 日報 | 可選查看 | trade 結算、日報 |
| 14:00–15:00 | TWN 先開、TXF 未開：暖身觀察（不進場） | 記錄跳空與開盤價差 | — | — |
| 15:00–05:00 | **夜盤監控**（主力時段，跨日） | 每小時執行監督 | 只看 S0 / S1 | 訊號、部位、損益 |
| 每 5 分鐘 | watchdog 心跳檢查 | 判讀並告警 | 只在 S0 時回應 | 告警紀錄 |
| 每週一 18:00 | — | 研究迴圈 + Red Team 審查 | 批准／否決 | 研究報告 → S3 |
| 每月 | — | 風險參數與憑證到期檢查 | 覆核 + 備份還原演練 | 決策紀錄 |

---

## 10. 現況 vs 目標（差距清單）

| # | 缺口 | 影響 | 建議做法 | 優先 |
|---|---|---|---|---|
| G1 | 交易週期沒有 `cycle_id`，狀態機藏在 `position.json` | 無法回答「這筆單屬於哪個訊號」，對帳靠人眼 | 建 `core/cycle.py`（狀態機）+ journal `cycle_id` 欄 | **P0** |
| G2 | 兩套 position（引擎 SQLite vs `data/sgx/position.json`） | 重啟/多進程時可能不一致 | 單一 writer：引擎寫 journal，腳本只讀；或統一 `core/position.py` | **P0** |
| G3 | ~~TWN 報價是 yfinance（日盤凍結）~~ | ~~日盤關閉、夜盤用估算，價差可能失真~~ | ✅ **已完成（2026-12-17）**：MDC 即時報價接上（`monitor/shioaji_quote.py`）、`QuoteSource` 抽象實作、日盤已重開 | ✅ |
| G4 | 訊息沒有分級/SLA | 人會漏看或疲勞 | `ops/alerts.py`：S0–S3 路由 + 去重 | P1 |
| G5 | AI 監看靠排程輪詢，不是事件驅動 | 反應慢（分鐘級），也可能空轉 | `WATCH_ON/OFF` 寫檔 + AI agent 讀；或本機 HTTP 事件 | P1 |
| G6 | dashboard 非常駐、無多帳戶/歷史 | 「24 小時所有帳戶商品」做不到 | 面板抽成服務（Windows 服務/排程器）+ 唯讀 API | P1 |
| G7 | 部分成交/改單/取消處理薄 | 極端行情下可能重複下單 | `execution/order_state.py` 補狀態機 + 冪等 client order id | P1 |
| G8 | 沒有「研究→參數集→上線」流程 | 回測結論與實盤參數可能脫節 | 參數集版本化（YAML + tag），上線需人批准 | P2 |
| G9 | 分層約束沒有 CI 檢查 | AI 或新人可能把 broker 拉進 AI 層 | `scripts/check_layering.py` + CI | P2 |
| G10 | 時區/交易日曆靠主機 | 換機或改時區就錯 | 全部 `datetime.now(TAIPEI)`，日曆由檔案驅動 | P2 |
| G11 | 憑證/備份無自動檢查 | 到期日當天開天窗 | `doctor` 檢查憑證到期 + 備份還原演練 | P2 |
| G12 | **兩條執行路徑**：`engine/kernel.py`（live 在用）與 `execution/officer.py`+`router.py`（只有測試在用） | 責任不清，哪天有人接上 officer 就等於繞過 kernel 的風控與稽核 | 收斂成一條（保留 kernel，router 降為純 adapter 或刪除），並加 H1 檢查 | **P0** |

---

## 11. 開發順序（依架構，不依感覺）

| 階段 | 目標 | 對應缺口 | 驗收 |
|---|---|---|---|
| **A. 顯式化** | 把隱含狀態變成規格 | G1、G2 | 一個 cycle 可在 dashboard 從訊號追到損益 |
| **B. 可信資料** | TWN 真實報價 + 品質閘門 | G3、G10 | 夜盤 + 日盤價差與權威來源誤差 < 門檻 |
| **C. 安全執行** | 下單/成交/對帳冪等 | G7、G9 | 模擬亂序/重複回報測試通過 |
| **D. 訊息與呈現** | 分級通知 + 24/7 面板 | G4、G6 | S0 15 分鐘內到達；面板連續 7 天不中斷 |
| **E. AI 編排** | 事件驅動監看 + 對帳報告 | G5、G8 | AI 監看窗開啟率 100%、誤報率 < 5% |
| **F. 治理** | 參數集版本化、憑證、備份 | G11 | 一次完整還原演練 |

> 順序理由：**先讓「一輪交易」可被看見（A），再讓「看到的數字可信（B）」，才談自動化與 AI（E）。**
>
> 決策已定為「以引擎為主幹（a）」；具體的 7 個實作步驟（M1–M7，含兩腿商品與 legging 防護）見 [CODE_MAP.md §8](CODE_MAP.md)。

---

## 12. 待你確認的設計選擇

| # | 問題 | 選項 | 影響 |
|---|---|---|---|
| Q1 | AI 是否允許「建議停線」並由 L1 自動執行？ | (a) 只能建議給人 (b) 可觸發自動降級（不改倉、只禁新倉） | 決定 L1 要不要接受 AI 的請求；(b) 反應快，但必須另設誤報門檻與可觀測性 |
| Q2 | 訊號與 AI 監看用「檔案」還是「本機 HTTP/WebSocket」？ | (a) 檔案（現況，簡單可稽核） (b) HTTP 事件（低延遲） | 影響 G5 實作 |
| Q3 | 多帳戶/多商品要不要現在納入？ | (a) 單帳戶單商品先做深 (b) 先做抽象層 | 影響 F8/F3 設計 |
| Q4 | 日盤要不要在 TWN 報價接好後立刻開？ | (a) 開 (b) 先 paper 兩週 | 影響 `DAY_SESSION_ENABLED` |
| Q5 | 停機後「自動恢復」容許到什麼程度？ | (a) 全自動重啟 (b) 需人確認 | 影響 §7 升級階梯 |

---

## 13. 無人值守模式（目標形態）

> 前提：開盤與夜盤時段，人可能在上班、通勤或睡眠。**系統必須在沒有人回應的情況下自己跑完一整輪，並在異常時自己退到安全狀態。**
> 這一節把「無人」當成預設情境，而不是例外。

### 13.1 自主等級

| 等級 | 名稱 | 進場 | 出場/停損 | 參數變更 | 人的在線需求 | 狀態 |
|---|---|---|---|---|---|---|
| A0 | 全人工 | 人 | 人 | 人 | 全程 | 過去 |
| A1 | 監控自動 | 人 | 人 | 人 | 全程 | — |
| A2 | 進場自動 | 系統 | 人 | 人 | 開盤時段 | 過渡 |
| A3 | 進出場全自動 | 系統 | 系統 | 人 | 不需要 | **短期目標** |
| A4 | 無人值守 | 系統 | 系統 | 人（離線批准） | 不需要 | **最終目標** |

A3 與 A4 的差別只有一個：**A4 要求「人不在線時，系統仍能維持 A3」**——包含開盤前自檢失敗、當機重啟、對帳不一致、AI 掛掉。這也是 §13.3～§13.6 存在的理由。

### 13.2 三層防線（你指定的模型，補上時間尺度）

```mermaid
flowchart LR
    subgraph L0["L0 硬防線 · 毫秒–秒 · 程式"]
        A0a["tick 停損 / 停利"]
        A0b["風控閘門<br/>口數 / 保證金 / 時段"]
        A0c["券商條件單<br/>（若支援）"]
    end
    subgraph L1["L1 AI 防線 · 秒–分 · AI"]
        A1a["異常偵測"]
        A1b["只收緊<br/>禁新倉 / 降口數"]
    end
    subgraph L2["L2 人 · 小時–日 · 人"]
        A2a["事後覆核"]
        A2b["政策與參數"]
    end

    A0a --> A0b --> A0c
    A0c -->|"仍異常"| A1a
    A1a --> A1b
    A1b -->|"仍異常"| A2a
    A2a --> A2b
    A2b -->|"下次上線"| A0b
```

| 層 | 時間尺度 | 誰 | 可以做 | 絕對不能做 | 這一層失效時 |
|---|---|---|---|---|---|
| **L0 硬防線** | 毫秒–秒 | 策略 + `RiskManager` + 券商條件單 | 停損停利、口數、保證金、時段、漲跌停、資料品質、強制平倉 | 判斷「這筆值不值得賺」 | 系統**不該**上線（這層是地基） |
| **L1 AI 防線** | 秒–分 | AI 監管 | 觀察、對帳、**只收緊**（禁新倉、降口數）、升級通知 | 放寬限制、下單、改停損、取消訂單 | 忽略它（TTL 到期自動失效），交易照跑 |
| **L2 人** | 小時–日 | 人 | 政策、參數、事後覆核、緊急停機 | 即時介入（不在線） | 不影響（L0/L1 已處理） |

**關鍵設計**：L1 是**棘輪（ratchet）**——只能讓系統更保守，不能更冒險。所以 AI 誤判的最壞後果是「少賺」，不是「多賠」。而 AI 不在線時，L0 仍然獨立運作。

### 13.3 無人應答的預設動作

> 每一列都是「人在睡覺時，系統會自己做的事」。表中沒有「等待指示」。

| # | 情境（偵測到） | 自動動作 | 恢復條件 | 通知 |
|---|---|---|---|---|
| 1 | 開盤前自檢失敗（憑證／連線／資料） | 進入 `NO_TRADE_DAY`，不開倉 | 自檢通過（每 5 分鐘重試） | S2 |
| 2 | 行情斷線 30–120s（持倉中） | 切換備援源；維持停損在券商端 | 資料恢復且對帳一致 | S1 |
| 3 | 行情斷線 > 120s（持倉中） | **平倉**（L0，不等 AI） | 手動或次日重啟 | S0 |
| 4 | 資料品質 critical（未持倉） | 禁新倉（`DEGRADED`） | 品質連續 N 分鐘正常 | S1 |
| 5 | 部位與券商不一致 | 停止交易 → 自動對帳 3 次 → 仍不一致則強制平倉 | 對帳一致 | S0 |
| 6 | 單日虧損達上限 | 平倉 + 當日停止 | 次日自動重置 | S0 |
| 7 | 連續 N 筆停損 | 口數降 50%（只降不升）；再 N 筆 → 停線 | 隔日或人解除 | S1 |
| 8 | margin call / 可用保證金不足 | 平倉至安全水位 | 保證金恢復 + 自檢通過 | S0 |
| 9 | 程式當機 | 排程器重啟 → `RECONCILING` → 對帳 → 恢復或維持 flat | 對帳一致 | S0 |
| 10 | AI 判定異常（`ai_hold`） | 只禁新倉（不影響既有部位與停損） | AI 解除或 TTL 到期 | S1 |
| 11 | 任一腿報價延遲超過策略容忍值（例：MTWN 延時） | `DEGRADED`：禁新倉，**允許平倉與停損** | 延遲回到容忍值內 | S1 |

**共同規則**：
- 任何動作**先做安全處置，再通知**（通知延遲不能延誤平倉）。
- 每個動作寫入 journal：`trigger`（哪條規則）、`evidence`（當時數值）、`action`、`result`。
- 恢復一律需要「flat + 對帳一致 + 自檢通過」，三者缺一不可。

### 13.4 AI 的棘輪權限（`ai_hold`）

AI 唯一能直接影響交易的手段是一個**只能收緊**的檔案：

```json
{
  "hold": true,
  "scope": "new_entries",
  "reason": "TWN 報價停滯 90s，價差可能失真",
  "issued_by": "agent/watch",
  "issued_at": "2026-12-11T22:31:00+08:00",
  "ttl_min": 120
}
```

| 規則 | 說明 |
|---|---|
| AI 只能寫 `hold=true` | 不能寫 `false`（解除只能靠 TTL 到期或人清除） |
| L1 只讀不寫 | 讀到 `hold=true` → 禁新倉；既有部位照原停損走 |
| 檔案壞掉／過期 | **忽略**（fail-open）：AI 是額外層，不該因它故障而停擺 |
| 不能表達「加大」 | schema 沒有這個欄位（架構層禁止） |
| 每次 hold 都要有 `evidence` | 事後可檢討 AI 是否誤判 |

### 13.5 自動恢復與防抖（避免反覆進出）

| 規則 | 值（可設定） | 為什麼 |
|---|---|---|
| 恢復前置條件 | flat + 對帳一致 + 自檢通過 | 帶倉恢復等於賭 |
| 兩次恢復最小間隔 | 15 分鐘 | 避免抖動 |
| 同日恢復次數上限 | 3 次 | 超過 → `NO_TRADE_DAY` |
| 每小時重啟上限 | 3 次 | 防 crash loop 造成重複下單 |
| 重啟後第一件事 | `RECONCILING`（先對帳） | 不知道部位就不准交易 |
| 恢復決策紀錄 | journal：誰觸發、依據哪些檢查 | 事後可追 |

### 13.6 異地心跳（dead man's switch）— 全自動的必要條件

**問題**：本機 watchdog 如果機器死了、斷電了、斷網了，它也會一起死，於是「沒消息」看起來跟「一切正常」一樣。

| 方案 | 做法 | 成本 | 涵蓋 |
|---|---|---|---|
| **區網另一台機器（Mac mini + DSH）** | 每 5 分鐘檢查 Windows 的最後心跳，超過 30 分鐘 → S0 | **0（已存在）** | 機器／程式全掛（同網段） |
| **Telegram 定時心跳** | 每 15 分鐘送一則極短心跳；停止即異常 | 0 | 機器／網路全掛 |
| 雲端 cron | 外部服務 ping 你的端點，連續 2 次失敗告警 | 低 | 同上（且不依賴你的網路） |
| **券商條件單** | 進場同時掛停損單 | 中 | 本機全掛仍能出場 |
| UPS + 4G | 停電／斷網 | 中 | 基礎設施 |

**建議組合**：Mac mini 心跳監看（已具備，部署細節見 [CODE_MAP.md §9](CODE_MAP.md)）+ Telegram 心跳 + 券商條件單（若 Shioaji 支援，作為最終防線）。
沒有異地心跳，就不該稱為「無人值守」——因為你無法區分「系統正常」與「系統死了」。

### 13.7 殘餘風險（誠實列出，不假裝能消滅）

| 風險 | 能自動化嗎 | 緩解 | 最壞情況 |
|---|---|---|---|
| 券商 API 全面故障 | ❌ | 條件單、備援券商 | 留倉過夜 |
| 斷電／斷網 | 部分 | UPS、4G、異地心跳 | 留倉至隔日 |
| 策略慢性失效 | ✅（可偵測） | 偏離監控、回撤上限、停線 | 慢慢虧（有上限） |
| 跳空／黑天鵝 | ❌ | 只能力控（小口數、分散） | 單日大虧 |
| 程式 bug | 部分 | 測試、分層約束、紙上交易、KILL | 錯單（需對帳抓） |
| AI 誤判 | ✅（設計上） | 棘輪（只收緊）、TTL、事後檢討 | 少賺 |
| 人為誤改參數 | 部分 | 參數集版本化、review、回滾 | 需回滾 |

> **結論**：無人值守的目標不是「零風險」，是「**風險有上限、失效可被發現、恢復有路徑**」。做不到這三件事的環節，就不該放進自動迴圈。

---

## 附錄 A：名詞對照（文件 ↔ 程式）

| 本文件 | 程式 |
|---|---|
| 交易核心 | `src/tw_futures/engine/`、`risk/`、`broker/` |
| 監看窗 WATCH | `signal.json.pre_alert`（現況） |
| 交易週期 cycle | `position.json` 的一次「進場→出場」 |
| 訊號 | `monitor_spread.py` 的 `signal` dict |
| 風控閘門 | `RiskManager.screen_entry()` |
| 三道鎖 | `production` + `ENABLE_LIVE_TRADING` + `--confirm-live` |
| 升級階梯 | `watchdog*.py` + `supervise_spread.py` + Telegram |
| 看盤抽象（換券商） | `monitor/quote_source.py`（`QuoteSource` + `make_quote_source("shioaji"\|"kgi")`） |
| 價差訊號（純函數） | `monitor/signal.py`（`compute_spread` / `decide_signal`） |
| 下單抽象（換券商） | `broker/factory.py`（`make_broker(name="shioaji"\|"kgi")`）＋ `config.yaml` 的 `broker:` 欄位 |

## 附錄 B：與 Windows 遷移的關係

| 本架構元件 | Windows 上的落地方式 |
|---|---|
| L1 常駐核心 | 工作排程器（`AtStartup` + `run_daemon.cmd`），`ExecutionTimeLimit=PT0S` |
| TWN 行情（F1） | 永豐 SPF MDC 橋接（x64 DLL，見 `spf-twn`） |
| L2 AI | DSH agent 排程（event-driven 或每 5 分鐘） |
| 通知（F6） | Telegram（與 OS 無關） |
| 面板（F8） | 同一個 `dashboard.py`，改成常駐服務 + 開機啟動 |
| 憑證（F9） | `.env` + `icacls`；`.pfx` 放 `C:\trading\certs` |
