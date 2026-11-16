# GitHub 與主機移植 Runbook

> 日期：2026-11-16 ｜ 版本：0.90.0

## 1. 要不要上 GitHub？

**建議要，但只放程式碼與文件，不放資料與 secret。**

理由：

- 版本控制、备份、diff、rollback
- 換主機時只需要 clone
- 不需要把 1 GB 資料塞進 git

目前 repo：

- tracked files：291
- `.git`：1.9 MB
- 專案總大小：1.0 GB
- 大部分是 ignored 資料

## 2. 不進 Git 的東西

已在 `.gitignore`：

```text
.env
data/bars/          373 MB
data/twse/           82 MB
data/asof/           82 MB
data/taifex/        428 MB
data/finmind/
data/journal.sqlite  28 MB
reports/
```

另外不可進 Git：

- Shioaji API key/secret
- FinMind token
- CA 憑證
- 券商帳號
- 原始資料（授權限制）

## 3. 建議 GitHub 設定

使用 **private repo**：

```bash
git remote add origin git@github.com:<你的帳號>/tw-futures-trader.git
git push -u origin main
```

不要用 public repo，除非確定：

- 沒有 secret
- 沒有授權資料
- 沒有個人交易資訊

## 4. 換主機需要準備什麼

最快：

```bash
git clone ... tw-futures-trader
cd tw-futures-trader
./scripts/bootstrap.sh
./scripts/reproduce.sh
```


### A. 程式

```bash
git clone git@github.com:<你的帳號>/tw-futures-trader.git
cd tw-futures-trader
python3.9 -m venv ../.venv
source ../.venv/bin/activate
pip install -r requirements.txt
```

### B. Secret

從 `.env.example` 重建 `.env`：

- `SJ_API_KEY`
- `SJ_SEC_KEY`
- `FINMIND_TOKEN`
- 其他券商設定

不要用 email/聊天傳 token。

### C. 資料

三種方式：

1. 從舊主機複製 `data/`（最快，1 GB）
2. 用下載腳本重建
3. 只複製必要資料（TAIFEX、FinMind、bars）

建議用外接硬碟或加密雲端備份 `data/`。

### D. 重建順序

```text
1. TAIFEX raw
   scripts/taifex_download.py
2. 指數期貨連續合約
   scripts/index_futures_continuous.py
3. 股票期貨連續合約
   scripts/taifex_continuous.py
4. 流動性面板
   scripts/futures_liquidity.py
5. as-of universe / leaders
   scripts/build_asof_universe.py
   scripts/asof_leaders.py
6. FinMind 市場資料
   scripts/finmind_market.py
7. bars / 其他資料
```

### E. 驗證

```bash
../.venv/bin/python -m tw_futures doctor
../.venv/bin/python -m pytest -q
../.venv/bin/python scripts/data_steward.py --asof $(date +%F)
```

### F. DSH Agent 排程

DSH 排程與 profile 不在 repo。

換主機後需要重建：

- Research Agent
- Data Steward
- Paper Signal
- Ops Monitor
- Risk Manager
- Red Team Reviewer

排程設定見 `docs/architecture/AGENT_SCHEDULES.md`。

## 5. 資料備份策略

| 資料 | 備份方式 |
|---|---|
| 程式/文件 | private GitHub |
| `data/` 1 GB | 外接硬碟 / 加密雲端 |
| `.env` | 密碼管理器 |
| `reports/paper` | 雲端或 git 以外備份 |
| `journal.sqlite` | 定期備份 |

## 6. 不建議

- 把 428 MB TAIFEX raw 放 GitHub
- 用 Git LFS 存所有 bars（成本/速度不划算）
- 把 `.env` commit
- 把 FinMind 原始資料公開
- 把 paper/live 帳戶資訊進 repo

## 7. 結論

> **GitHub private repo 放程式碼；資料與 secret 分開備份；換主機用 clone + data restore + DSH schedule 重建。**
