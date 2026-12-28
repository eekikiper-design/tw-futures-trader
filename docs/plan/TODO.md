# 待確認與應辦清單（單一入口）

> 2026-12-11｜用途：**單一入口**。每次動工前先看這張表，做完就把狀態改掉。
> 相關：[FUNCTIONAL_ARCHITECTURE](../architecture/FUNCTIONAL_ARCHITECTURE.md)、[CODE_MAP](../architecture/CODE_MAP.md)、[WINDOWS_MIGRATION](../architecture/WINDOWS_MIGRATION.md)

---

## 2026-12-21 收斂版（現在還缺的作業，單一追蹤表）

> 下方舊的 A/B/C/D/E 保留作歷史基線。**動工前只看這一節。**

### 上實盤前必補（依序）

| # | 作業 | 說明 | 性質 |
|---|---|---|---|
| 1 | **券商運維驗收 C** | 正式 SDK/CA/權限、急停處置、人工接管 | 🔶 進行中：**國內腿 TXF 下單流 ✅**（Shioaji 測試環境，送單→回報→成交→Filled）；**海期腿 TWN/MTWN 下單鏈路 ✅**（2026-12-28：.NET 簽章替代通過 8042、額度 100 萬解 99QB、新單 940040「1 口OK」＋刪單「刪 1 口成功」）；剩：急停/人工接管演練＋1 口實單來回驗證 |
| 2 | **B2 接券商 SDK** | `execution/ledger.py`＋`reconcile.py` 接 Shioaji/SorAPI 三方對帳 | 軟體，接 #1 |
| 3 | **實盤演練** | kill -9 砍進程→重啟對帳不重複下單；盤中 30-60s 定時對帳 | 接 #2 |
| 4 | **三道鎖＋L3 人核准** | 首筆實盤由你核准範圍/口數/有人值守 | 最後一關 |

### 上實盤前必確認（數字/規則，查證類）

| # | 作業 | 現況 |
|---|---|---|
| 5 | **保證金官方數字** | ✅ TX 70.1萬、TWN US$12,210、MTWN US$1,210（2026-12-22 查證，SGX 12/21 生效；會變動，實盤前再核對） |
| 6 | **資金安全水位** | ✅ 依官方保證金重算 ≈ **196.9萬**（原始 142.3萬 + MDD + 20% 緩衝；2026-12-24） |
| 7 | **TWN 最後交易日規則** | ✅ SGX §2.9 = 倒數第二個台灣營業日，與實作一致 |

### 不阻斷、建議補

| # | 作業 |
|---|---|
| 8 | 個股期貨支線保證金 40% 上限（備案） |
| 9 | 舊 TODO 決策（A1 停損空間、A3 參數集…） |
| 10 | ~~TWN 12/21 tick 回補~~ ✅ 已補到 12/21（SGX 已釋出） |

---

## A. 需要你確認的決策（不確認就會做錯方向）

| # | 問題 | 選項 | 我的建議 | 卡住什麼 | 狀態 |
|---|---|---|---|---|---|
| A1 | 停損掛在哪個空間？ | (i) 只掛 s (ii) 只掛 TWD (iii) 兩者都掛 | (iii) 先到先觸發 | `SpreadSpec` 的 `stop_distance` 語意 | ⬜ 待確認 |
| A2 | 回測報酬要不要加「TWD 換算層」？ | (i) 保留 s (ii) 全部換 TWD (iii) 兩者並列 | (iii) | paper 對照的比較基準 | ⬜ 待確認 |
| A3 | 1:18 要不要寫進 `config/`？ | (i) 寫 (ii) 留在程式 | (i) | 避免重複計算、避免文件漂移 | ⬜ 待確認 |
| A4 | 策略真相來源在哪？ | (i) 本 repo (ii) `taiex-twn-spread` (iii) Mac mini | 先確認再動工 | 會不會重寫已存在的程式 | ⬜ 待確認 |
| A5 | Windows 是正式主機嗎？ | (i) 是，Mac mini 只做 AI (ii) 反過來 | (i) | 部署與排程 | ⬜ 待確認 |
| A6 | Mac mini 用哪種通道？ | (i) 反向推送 (ii) SSH (iii) SMB (iv) git | (ii) SSH 最好用 | 我能不能看到另一台的進度 | ⬜ 待確認 |
| A7 | 18 口是名目 19.4 的取整，還是 beta 調整？ | 兩者 | 記進參數集 | 殘餘 7% 淨暴露是否刻意 | ⬜ 待確認 |
| A8 | 日盤要不要開？ | (i) 有即時 MTWN 再開 (ii) 先用延時觀察 | (i) | `DAY_SESSION_ENABLED` | ⬜ 待確認 |

## B. 需要你提供的資源

| # | 項目 | 用途 | 目前狀態 |
|---|---|---|---|
| B1 | Shioaji API Key / Secret | TXF 即時行情、下單 | ❌ 本機無 `.env` |
| B2 | 永豐期貨 SPF 行情 host / user / pwd | MTWN 即時報價 | ✅ 2026-12-15 驗證：登入成功、`MTWN.2612` 即時 bid/ask 已通（`203.66.91.31:443`，帳密有效） |
| B3 | Mac mini IP（或主機名） | 讀取另一台進度、AI 層 | ❌ 未知 |
| B4 | `data/` 歷史資料（約 1 GB）＋ `journal.sqlite` | 回測、對帳 | ❌ 僅 repo 內 168 MB |
| B5 | 既有回測的輸出/參數集（若在另一個 repo） | 對照 parity | ❌ 未取得 |
| B6 | **CA 憑證啟動** | 上實盤前置 gate：`api.margin()` 查保證金、真實下單都需 `signed=true` | ✅ 完成：簽署已生效（`signed=true`）、production `margin`/`list_positions` 正常（equity=0 未入金）。**保證金採「下單後自動從銀行帳戶圈存」，故資金 gate = 銀行帳戶餘額 ≥ 安全水位 ≈ NT$194 萬（不需手動入金）** |
| B7 | **海期（SGX）帳戶 + 下單 API** | 富台指（TWN/MTWN）下單，走永豐海期 SorAPI | ✅ 完成（2026-12-18）：海期帳戶已開立（`F002000-2205757`，mkt=10），SOR 下單主機 `210.59.255.56:6003` 連線成功。**另修了官方 `PySorClient.py` 帳戶名 BIG5 解碼 bug（UTF-8 → cp950）**。⛔ **2026-12-22 下單 `LoadCert` 回 `ERR_CertStore`（真因非 sgnact）**：憑證（`P120999583`，期貨=證券同一張）已在 My 儲存區、Procmon 確認開得到；缺的是 **`Cubic.CSTC.SorApi.SinoPac#DigSgnCreater` 簽章 CSP 元件**（精誠 Systex／凱衛 Kway），待券商提供。 |

> **保證金帳戶澄清（2026-12-18，營業員告知；2026-12-24 更新）**：國內（TXF）/ 國外（MTWN）保證金**法定分開（不同專戶），但可自動互轉**，實務上等於一個資金池。所以**資金 gate = 銀行帳戶餘額 ≥ 安全水位（NT$196.9萬，2026-12-24 官方保證金重算）**；海期權益可直接查 SorAPI 的 `QBal`（`margin_check.py --sor`）。

## C. 系統應辦（含順序）

| # | 工作 | 產出 | 前置 | 狀態 |
|---|---|---|---|---|
| C1 | **即時商品資料源 → K 線圖** | `tools/live_chart/`（feed + server + 頁面） | 無（先用 Yahoo 延遲源） | ✅ 2026-12-11 |
| C2 | 價差參數集 | `config/spread.yaml`（1:18、s 定義、w、成本、門檻、保證金） | A3 | ✅ 2026-12-15 |
| C3 | `QuoteSource` 介面 | `src/tw_futures/data/quotes.py` | C1 驗證後 | 🔶 MDC 已接（`spf-twn`），formal 介面未做 |
| C4 | `SpreadSpec` + 三處去重 | 單一 s 公式（monitor/backtest/chart 共用） | C2 | ⬜ |
| C5 | `SpreadStrategy` 搬移 + parity | `strategy/spread_zscore.py` + 比對腳本 | C4 | ⬜ |
| C6 | journal 整合（取代 CSV） | 腳本寫 SQLite | C5 | ⬜ |
| C7 | TWD 換算層（回測↔部位） | 報告多一欄 | A2 | ⬜ |
| C8 | 兩腿 broker + legging 防護 | `broker/spread_*.py` + 注入測試 | C5、B2 | ⬜ |
| C9 | 通知單一出口（S0–S3） | `alerts.py` | C6 | ⬜ |
| C10 | 無人值守：`ai_hold`＋異地心跳 | 讀檔 + Mac mini 監看 | C6、A6 | ⬜ |
| C11 | Windows 環境（venv、排程） | `.venv`、工作排程器 | 無（可平行） | 🔶 venv ✅／排程 ⬜ |
| C12 | CI 加 windows-latest | `.github/workflows/ci.yml` | C11 | ⬜ |

## D. 已封鎖（等前面完成才動）

| 項目 | 被誰擋 |
|---|---|
| 實盤下單 | B1、B2、**B6（CA 憑證）**、C8 |
| MTWN 即時價差交易 | B2 |
| 無人值守上線 | C9、C10 |
| 完整回測重現 | B4、B5 |
| Mac mini 協作 | B3、A6 |

## E. 紅隊複核待修（2026-12-17，獨立 Red Team 對抗式審查）

> 報告：[RED_TEAM_REVIEW_2026-12-17](../architecture/RED_TEAM_REVIEW_2026-12-17.md)
> 結論：**❌ 目前不能上實盤**（7 🔴 + 15 🟡 + 8 💡）。現在 PAPER 無立即危險，實盤前必修。

### E1 阻斷（🔴，實盤前必修）

| # | 檔案:行 | 問題 | 狀態 |
|---|---|---|---|
| R1 | `spread_broker.py:70` | legging 只攔 `OrderRejected`，其他例外讓第一腿裸露 | ✅ `SpreadBroker3` 攔所有例外＋回沖 |
| R2 | `spread_broker.py:73-75,90-102` | 回沖失敗被當成功、用「原始口數」而非「實際成交口數」 | ✅ `SpreadBroker3` 回沖用實際成交口數 |
| R3 | `shioaji.py:701-744` | 不驗證成交口數，部分成交破壞 1:18 對沖 | ✅ 已有 `fill.qty` 驗證（738-740） |
| R4 | `shioaji.py:616-637` | 逾時取消失敗未確認，留「幽靈單」 | ✅ 取消後 re-poll＋未終態標 unresolved |
| R5 | `shioaji.py:648-657` | 「最底層硬風控」形同虛設（只擋 kill switch + 口數） | ✅ production 加帳務/追繳/可用保證金檢查 |
| R6 | `shioaji.py:549-563` | 帳務失敗靜默回退錯誤權益（fail-open） | ✅ production stale → 拒單（fail-closed） |
| R7 | 多處 | 時區混用 naive / tz-aware | ✅ `shioaji_quote.py` 改用 tz-aware TAIPEI |

### E2 建議（🟡，實盤前修或查證）

- **需人工確認 4 項**：`PartFilled` 枚舉值、夜盤 15:00 vs 17:25、18 口 vs `max_order_contracts`、近月契約排序。
- 其餘 🟡（`position.json` 非原子寫、`signal` 未防 `std==0`、TWN 回退符號寫死、帳密遮罩、持倉中報價斷線停損停擺…）見報告。

### E3 驗證方式（使用者建議：用接近實盤的測試確認輕重）

補測試：legging 非 `OrderRejected` 例外、部分成交回沖、1:18 比率不變量、取消逾時幽靈單、帳務 stale 阻斷、UTC 時區判斷。

---

## 本輪（C1）要做什麼

**目標**：把「行情 → 1 分 K → 瀏覽器 K 線圖」這條線打通，且**換資料源不用改圖**。

| 項目 | 這輪做 | 這輪不做 |
|---|---|---|
| 資料源 | Yahoo（延遲）可跑；Shioaji / SPF 留 adapter 接口 | 不申請憑證、不接 SPF |
| K 線 | 1 分 candlestick + 成交量 + 每 5 秒更新 | 不做多商品疊圖、不做指標 |
| 存放 | `data/live/{symbol}_1m.json` + `.csv` | 不進 git、不進 journal |
| 位置 | `tools/live_chart/`（暫放，之後併入 `src/tw_futures/data/quotes.py`） | 不改 `src/`、不動引擎 |

**驗收**：
1. `python tools/live_chart/feed.py --symbol MTWN-Z26.SI` 持續產生 bars，且 `data/live/*.json` 會長大。
2. `python tools/live_chart/server.py` → 開 `http://127.0.0.1:8790` 看到 K 線，5 秒自動更新。
3. 換 `--symbol TWN-Z26.SI` 不改任何頁面程式碼。

**本輪結果（2026-12-11）**：

| 驗收項 | 結果 |
|---|---|
| Yahoo 取價（MTWN/TWN） | ✅ 211 / 286 根 1 分 K |
| CSV 回放（TXF，close-only） | ✅ 600 根（O=H=L=C，正常） |
| `/api/bars`、`/api/symbols`、`/` | ✅ 200，JSON/HTML 正確 |
| 換 symbol 不改頁面 | ✅ 三個 symbol 共用同一頁 |
| 頁面 JS 語法 | ✅ `node --check` 通過 |

**下一輪（C2/C3）**：把 1:18 與 s 定義寫進 `config/spread.yaml`；接 Shioaji（需 B1）讓 TXF 變即時。
