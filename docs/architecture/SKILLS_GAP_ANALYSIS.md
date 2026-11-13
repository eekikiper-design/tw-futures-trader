# AI Agent Skills 清單比對與專案缺口

> 日期：2026-11-13 ｜ 目的：用 GitHub 上可信的 agent skills 清單，比對本專案任務，補齊技能與找出缺口。

---

## 1. 搜尋來源

| Repo | 內容 | License | 評價 |
|---|---|---|---|
| [VoltAgent/awesome-agent-skills](https://github.com/VoltAgent/awesome-agent-skills) | 1,497+ skills，官方團隊 + 社群 curated | MIT | 最適合當索引；但仍是外部 skill，需逐一驗證 |
| [anthropics/skills](https://github.com/anthropics/skills) | Anthropic 官方範例：docx/pdf/pptx/xlsx、frontend-design、webapp-testing、mcp-builder、skill-creator | 多為 Apache 2.0（逐個確認） | 官方、品質高；webapp-testing 對 dashboard E2E 有價值 |
| [softaworks/agent-toolkit](https://github.com/softaworks/agent-toolkit) | 架構圖、DB schema、QA planner、commit、文件、planning | MIT | 與本專案缺口高度重疊 |
| [obra/superpowers](https://github.com/obra/superpowers) | brainstorming / writing-plans / TDD / debugging / code review / worktrees | MIT | 本機已安裝大部分 |
| [trailofbits/skills](https://github.com/trailofbits/skills) | differential-review、modern-python、testing-handbook、security | CC-BY-SA-4.0 | 安全/Python 品質強；ShareAlike，建議引用而非直接大量複製 |
| [LambdaTest/agent-skills](https://github.com/LambdaTest/agent-skills) | pytest / playwright / API / CI 測試 skills | MIT | 測試框架導向；部分綁 TestMu AI，選用 |
| [sickn33/agentic-awesome-skills](https://github.com/sickn33/agentic-awesome-skills) | 2,955+ skills | 未逐一確認 | 量大但品質參差；不建議 bulk 安裝 |

> 原則：**不因為 star 多就安裝**。先看 SKILL.md、scripts、license、是否綁外部 SaaS/金鑰。

---

## 2. 現有 skills（本機 catalog）

已安裝且直接可用：

- 規劃/流程：`brainstorming`、`writing-plans`、`executing-plans`、`karpathy-guidelines`
- 實作/品質：`test-driven-development`、`systematic-debugging`、`code-review`、`verification-before-completion`
- Review：`requesting-code-review`、`receiving-code-review`
- Git/分支：`using-git-worktrees`、`finishing-a-development-branch`
- 專案/團隊：`dsh-team-orchestration`、`subagent-driven-development`
- 金融：`finance-pro`、`shioaji`、`daily-market-report`、`finnhub-pro`、`a-stock-data`
- 視覺/文件：`python-dataviz`、`office`、`office-docx/xlsx/pptx`、`html-ppt`
- 安全：`agentaudit-skill`
- Skill 作者：`dsh-skill-authoring`、`writing-skills`

---

## 3. 任務 × Skills 比對

| 專案任務 | 現有 skill | 缺口 | 建議 |
|---|---|---|---|
| 架構規劃/重構 | writing-plans, brainstorming | 沒有 C4/Mermaid 圖 | softaworks `c4-architecture`、`mermaid-diagrams` |
| Code review | code-review, karpathy | 缺 security-focused diff review | Trail of Bits `differential-review`（注意 CC-BY-SA） |
| Python 品質/工具鏈 | 無專屬 | 缺 ruff/mypy/uv/pytest 最佳實務 | Trail of Bits `modern-python` |
| 單元/整合測試 | TDD, verification | 缺 QA 計畫/覆蓋率流程 | softaworks `qa-test-planner`；LambdaTest `pytest-skill`（選用） |
| Dashboard E2E | 無 | 沒有 Playwright/browser 測試 skill | anthropics `webapp-testing`（官方） |
| 資料庫/schema/migration | 無 | journal schema 無 migration | softaworks `database-schema-designer` |
| Git commit/PR | using-git-worktrees, finishing branch | 缺 commit 品質流程 | softaworks `commit-work` |
| 量化回測/策略研究 | finance-pro（偏基本面） | 缺本專案 backtest/WF/OOS 流程 | **已新增** `tw-futures-quant-research` |
| 資料品質/串流監控 | 無專屬 | 缺專案資料平台流程 | **已新增** `tw-futures-data-platform` |
| 安全/依賴 | agentaudit-skill | 缺 CI dependency audit | 可加 pip-audit/Snyk（另案） |
| 文件/交接 | writing-plans | 缺 session handoff/requirements clarity | softaworks `session-handoff`、`requirements-clarity`（選用） |
| Skill 設計/評估 | dsh-skill-authoring, writing-skills | 缺 skill 品質評估 | softaworks `skill-judge`（選用） |

---

## 4. 本次已補充的 project-local skills

放在 `<project>/.dsh/skills/`（rank 100，優先於全域）：

### `tw-futures-quant-research`

- 觸發詞：回測、walk-forward、OOS、參數網格、策略研究、交易歸因、避免過擬合
- 內容：
  - 開工前 quality gate
  - 標準 backtest → attribution → WF → OOS 流程
  - 成功標準（淨期望、PF、MDD、trades）
  - 不可違反的研究規則（不要用勝率選策略、不要 OOS 調參、小樣本無效）
  - QFF/2317/MTX 成本與 R1 換月陷阱

### `tw-futures-data-platform`

- 觸發詞：資料源、tick/bar、quality gate、stream monitor、status.json、dashboard、日報
- 內容：
  - Sources → DataHub → FeatureStore → MarketView → Execution → MonitorSnapshot 分層
  - `data/requirements.py` 的 DataKind/Feature/StrategySpec/CAPABILITIES
  - quality gate 與 stream quality 設定
  - dashboard/report API
  - 新增資料源/指標/策略的順序
  - 已知限制（backfill、sequence、depth）

> 這兩個是「專案專屬、可執行、含正確命令」的 skill，比安裝大量通用 skill 更能提升維護性。

### 本次已安裝的外部 skills（MIT）

以下三個已從 [softaworks/agent-toolkit](https://github.com/softaworks/agent-toolkit)（commit `3027f20`）移植到 `.dsh/skills/`，保留 MIT LICENSE 與 ATTRIBUTION，並清掉 DSH 不支援的 frontmatter：

| Skill | 用途 | 驗證 |
|---|---|---|
| `database-schema-designer` | schema / migration / index 設計 | catalog 已載入 |
| `c4-architecture` | C4 Context/Container/Component 圖 | catalog 已載入 |
| `mermaid-diagrams` | sequence/ERD/flow/C4 圖 | catalog 已載入 |

> 注意：DSH scanner 以 workspace 根為準，因此另外同步一份到 `<workspace>/.dsh/skills/`；專案內 `.dsh/skills/` 是 source of truth。

---

## 5. 建議安裝的外部 skills（未自動安裝）

### 高優先

1. **Trail of Bits `modern-python`**
   - 用途：uv/ruff/ty/pytest 現代 Python 工具鏈
   - 來源：<https://github.com/trailofbits/skills>（CC-BY-SA-4.0）
   - 注意：ShareAlike；建議以連結引用，若複製需遵守授權。

2. ~~softaworks `database-schema-designer`~~ ✅ 已安裝（見上）

3. **anthropics `webapp-testing`**
   - 用途：Playwright 測 dashboard（目前只有 HTML 結構 smoke test，沒有 browser E2E）
   - 來源：<https://github.com/anthropics/skills>（Apache 2.0，逐個確認）
   - 注意：需安裝 Playwright/browser；CI 成本較高。

4. ~~softaworks `c4-architecture` / `mermaid-diagrams`~~ ✅ 已安裝（見上）

### 中優先

5. **softaworks `qa-test-planner`**
   - 用途：補測試矩陣、邊界案例、回歸清單
6. **softaworks `commit-work`**
   - 用途：commit 拆分與訊息品質
7. **softaworks `reducing-entropy`**
   - 用途：重構時降低複雜度/重複
8. **Trail of Bits `differential-review`**
   - 用途：安全導向的 diff review（適合之後大重構）
   - 注意：CC-BY-SA-4.0

### 不建議

- 大量 AI 生成/bulk skill 清單（品質不可控）
- 綁定特定 SaaS/金鑰的 skill，除非確定會用
- 直接執行 `npx ...` 安裝未知 skill；先讀 SKILL.md 與 scripts

---

## 6. 專案缺漏與優化清單

| 缺口 | 影響 | 建議 |
|---|---|---|
| 沒有 C4/Mermaid 圖 | 架構只存在文字 | 用 c4/mermaid skill 產圖 |
| 沒有 DB migration | schema 一直 `CREATE TABLE IF NOT EXISTS` | schema_version + migration |
| 只有 pytest CI | 沒有 lint/type/coverage | ruff + mypy + pytest-cov（漸進） |
| 沒有 dashboard E2E | UI 改動只能 smoke test | Playwright + webapp-testing |
| 沒有 feature freshness | 只有 raw stream quality | FeatureFreshnessMonitor |
| 沒有 API schema 版本 | dashboard/status 契約易漂移 | JSON Schema / snapshot version |
| 沒有 dependency audit | 依賴風險 | pip-audit/Snyk in CI |
| 沒有 commit/PR 規範 | git 歷史品質不穩 | commit-work / PR template |
| 沒有 coverage 報告 | 不知道測試死角 | pytest-cov + badge |
| 沒有 benchmark | 品質檢查/回測可能變慢 | 小型 perf test |

---

## 7. 建議下一步

1. 先套用 **modern-python** 的 ruff/pytest 建議（不一次全開，先新 code）。
2. 用 **database-schema-designer** 規劃 schema migration。
3. 用 **webapp-testing** 補 dashboard E2E（至少登入/品質/report 三個 flow）。
4. 用 **c4/mermaid** 把架構文件視覺化。
5. 再考慮 security diff review。

> 技能不是越多越好；**能直接執行、與專案任務對齊、可驗證** 才有價值。
