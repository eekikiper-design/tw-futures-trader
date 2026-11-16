# 架構解耦與第三方審核評估

> 日期：2026-11-16 ｜ 版本：0.92.0
> 目的：降低維護成本、提高擴展彈性、讓 GitHub/其他 AI 更容易重現

## 1. 結論

### 需不需要第三方審核？

**需要，但採階段式，不是現在全面外包。**

| 階段 | 審核 | 必要性 |
|---|---|---|
| 現在（paper） | 內部 Red Team、同儕 code review | 高 |
| 推 GitHub 前 | 架構邊界 review | 中高 |
| live 前 | 量化風險、程式安全、執行/對帳 | **必要** |
| 商業化前 | 資料授權、法遵、資安 | **必要** |

第三方不是為了「蓋章」，是為了抓：

- lookahead / survivorship
- 執行與回測不一致
- secret / API 權限
- 資料授權
- 單點故障

### 需不需要 Decoupled architecture？

**需要，但用 modular monolith + ports/adapters，不要拆微服務。**

理由：

- 現在是單機 Python，拆服務只會增加維運成本
- 真正的問題是「邊界不清楚」，不是「服務不夠多」
- 先建立 contracts、ports、read models，再談拆分

## 2. 目前耦合問題

1. **scripts / src 邊界模糊**
   - 58 個 scripts，部分互相 import
   - 研究邏輯同時存在 `scripts/` 與 `src/tw_futures/research/`
2. **資料格式不統一**
   - raw 是 `Trading_money/max/min`
   - normalized 是 `volume/high/low/close`
   - continuous 又有 `adj_close`
3. **config 分散**
   - `config/config.yaml`
   - `config/portfolio.yaml`
   - `config/risk_limits.yaml`
   - `config/paper_small.yaml`
4. **presentation 耦合舊資料**
   - dashboard 讀 SQLite/status.json
   - 未整合 data health / paper / risk / research / agents
5. **agent/schedule 不在 repo**
   - DSH 排程存在 profile，不在 git
6. **沒有 dependency lock / reproduce script**
7. **execution 與 research 共用太多假設**
   - paper 用 TMF，研究用多市場；contract sizing 不同

## 3. 目標架構（Modular Monolith）

```text
tw_futures/
├── domain/          # 純模型、contract、metrics、事件；不依賴任何 adapter
├── ports/           # DataFeed / Broker / Repository / Presenter 介面
├── adapters/
│   ├── data/        # TAIFEX / FinMind / TWSE / CSV
│   ├── broker/      # paper / shioaji
│   └── storage/     # SQLite / JSON / CSV
├── research/        # 純研究 pipeline、實驗、特徵
├── portfolio/       # 部位、權重、風控
├── execution/       # order router、reconciliation
├── presentation/    # dashboard API、report renderer
├── ops/             # data health、monitor、risk checks
└── config/          # 單一 schema、環境區分
```

### 依賴規則

```text
domain ← research / portfolio / execution / presentation
ports  ← adapters
app    → ports
```

- domain 不能 import adapters
- research 不能 import broker
- presentation 只能讀 read model / API
- execution 只能透過 ports 呼叫 broker/data

## 4. 最小重構順序

不要重寫；先加 seam。

### Phase 1：Canonical contracts

- 定義 `Bar`, `Quote`, `Contract`, `Position`, `Order`, `Fill`, `ExperimentResult`
- 每個 data adapter 輸出同一 schema
- 加 `schema_version`
- 加 `data/manifest.json` 檢查碼

### Phase 2：Config 單一入口

- `config/config.yaml` 為 root
- 其他 config 變成 section 或 include
- 加 schema validation
- 加 `config.example.yaml`

### Phase 3：Research pipeline 套件化

- 把 `scripts/research_*.py` 的共用邏輯搬到 `src/tw_futures/research/`
- scripts 只做 CLI wrapper
- 每個 experiment 產生 `run.json`（參數、資料版本、成本、git commit）

### Phase 4：Presentation read model

- 建 `ops/status` API：
  - data health
  - paper
  - risk
  - agents
  - latest findings
- dashboard 只讀這個 API
- 不再直接讀 SQLite 細節

### Phase 5：Execution boundary

- `ExecutionOfficer` / `OrderRouter`
- paper 與 live 共用同一 interface
- reconciliation / kill switch
- 等期貨戶核准再做

## 5. GitHub 可重現清單

推 private repo 前應有：

- [ ] `.env.example`
- [ ] `requirements.txt` + lock（或 uv/pip-tools）
- [ ] `Makefile` 或 `justfile`
- [ ] `docs/ARCHITECTURE.md` 更新或指向 `PROJECT_MAP.md`
- [ ] `docs/architecture/PROJECT_MAP.md`
- [ ] `docs/architecture/DECOUPLING_AND_REVIEW.md`
- [ ] `docs/architecture/AGENT_SCHEDULES.md`
- [ ] `docs/architecture/MIGRATION.md`
- [ ] `data/manifest.json`（checksum + 下載來源）
- [ ] `scripts/bootstrap.sh`（建 venv、安裝、doctor）
- [ ] `scripts/reproduce.sh`（資料重建 + 測試）
- [ ] ADR 目錄 `docs/architecture/adr/`
- [ ] secret scan（gitleaks）
- [ ] license / data license 說明

## 6. 第三方審核 gate

### Gate A：GitHub 前（架構）

- 邊界是否清楚
- 有無循環依賴
- data contract 是否統一
- secret 是否外洩

### Gate B：live 前（量化 + 執行）

- lookahead / survivorship
- 回測 vs paper 一致性
- 成本、滑價、roll
- margin / kill switch
- 對帳

### Gate C：商業化前（法遵）

- FinMind/TAIEX/TWSE 授權
- 個資/交易資料
- 資安

## 7. 建議

1. **先推 private GitHub**：現在 repo 1.9 MB，適合備份
2. **不要大重寫**：先做 contracts、config、research pipeline、read model
3. **第三方 review 分階段**：GitHub 前架構 review；live 前量化/安全 review
4. **Dashboard v2 先做 read model**，不要直接接 SQLite/各 agent
5. **agent schedule 建 manifest**，讓其他 AI 可重建

## 8. 結論

> **Decoupled 是需要的，但應是 modular monolith 的邊界重構，不是微服務化。**
> **第三方審核應分階段，不應等所有東西做完才審。**
> **GitHub private repo + contracts + manifest + reproduce script，才是降低移植門檻的關鍵。**
