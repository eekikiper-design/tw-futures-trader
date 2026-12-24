# 營運手冊（價差監控自動化）— 記錄基準版

> 建立：2026-12-20。這是**記錄基準**，後續依實際執行狀況調整。定位：讓「人（物理層）」與「AI（軟體層）」各自知道該顧什麼、出事怎麼處理。

---

## 1. 職責分工

| 層 | 負責 | 職責 |
|---|---|---|
| **軟體層** | AI | 看管程式：監控／告警／自動重啟／稽核，維持程式能依策略交易、達成預設任務 |
| **物理層** | 人 | 硬體、網路、電力、券商帳戶可用性、開機 |

> 原則：軟體層的「掛掉自動恢復」由排程與 AI 負責；物理層（停電、斷網、硬體故障、券商 API 全面故障）超出軟體可控範圍，由人確保。

---

## 2. 常駐自動化架構（現況）

### 2.1 價差監控 5 程序（全 PAPER，不下單）

| 程序 | 命令 | 產出 |
|---|---|---|
| MDC 富台指報價橋接 | `spf-twn\twn_quote.py --root TWN` | SGX 即時報價 |
| MTWN 深度發布器 | `spf-twn\mtwn_quote.py` | `data/sgx/mtwn_depth.json`（解除 Paper 進場 blocked） |
| 價差監控 daemon | `monitor_spread.py --daemon` | `reports/sgx/spread_signal.json`（每分心跳）、paper 倉位 |
| 監控網頁 | `http.server 8791 -d reports` | `http://127.0.0.1:8791/sgx/txf_vs_twn_live.html` |
| 看板歷史發布 | `publish_dashboard_history.py --watch` | `reports/sgx/dashboard_history.json` |

### 2.2 維持常駐的機制

| 機制 | 載體 | 頻率 | 作用 |
|---|---|---|---|
| 自動啟動 | Windows 排程 `tw-futures-monitor`（登入觸發） | 登入一次 | 開機後自動拉起 5 程序 |
| keep-alive | 同上（重複觸發） | 每 5 分 | 掛掉 → 5 分鐘內自動重啟 |
| watchdog 告警 | `scripts/watchdog_spread.py`（併入 autostart） | 每 5 分 | 交易時段心跳 stale → Telegram |
| 接近門檻預警 | `monitor_spread.py`（\|Z\|>1.6 且 flat） | 每分 | 接近進場門檻 → Telegram（跨回才重發） |
| 保證金檢核 | DSH 排程 | 每 30 分 | `margin_check.py --live`，權益偏低 → Telegram |
| 日報複核 | DSH 排程 | 每天 08:05 | 產日報→`verify_report.py`→重建 `daily/index.html`→通知 |

> **watchdog 告警語意（2026-12-24 修正）**：`execution_check.reason` ∈ {evaluation_failed, sgx_exchange_depth_unavailable, baseline_unavailable} → 告警 `evaluation_blocked:<reason>`；`market_closed`（休市/換場）不告警。心跳停滯 >5 分仍告警；真故障另寫 `data/sgx/health_snapshot.json` 供診斷。

### 2.3 啟動器

- `scripts/run_monitor_autostart.cmd`（無 pause，**純 ASCII**，供排程）：watchdog 檢查 → **逐程序守衛**（twn_quote/mtwn_quote/monitor_spread/dashboard/8791 各自 tasklist/netstat 檢查，缺誰起誰）→ 不再只賭 port 8791（2026-12-24 起）。
- `scripts/run_monitor.cmd`（手動，有 pause）：一鍵啟動 5 程序（含沙箱 env 重導）。

> ⚠️ **batch 編碼坑（2026-12-20 實測）**：autostart 批次檔若含中文註解，在 DSH 沙箱的 cmd 編碼下會被解析壞掉（`set`／`start` 被截斷、Task Scheduler `LastTaskResult=255`）。**啟動器必須保持純 ASCII**（英文註解＋英文視窗名），守衛用 `netstat` 查 port 而非視窗標題（視窗標題比對不可靠）。

---

## 3. 中斷／重啟行為

| 事件 | 價差監控會停嗎 | 恢復 |
|---|---|---|
| DSH 換模型／壓縮／關 GUI／重啟 | **不會停**：監控 venv 已改**獨立 Python 3.12**（`C:\Users\User\AppData\Local\Programs\Python\Python312`），不再綁 DSH runtime；由 Task Scheduler 啟動的程序走出 DSH 沙箱 | （若仍掛）keep-alive 每 5 分自癒（ASCII batch） |
| DSH 升級 | 進行中的程序**不會**停 | 下次重啟時用新 runtime（需確認依賴） |
| 監控程式掛掉 | 是 | watchdog 告警＋5 分鐘內 keep-alive 自動重啟 |
| 電腦重開機 | 是 | 登入觸發＋keep-alive 自動拉起 |

---

## 4. 每日檢查清單（人，10 分鐘）

1. 看 Telegram 摘要（08:05 日報）→ 1 分鐘判斷「正常／異常」。
2. 開監控網頁 `http://127.0.0.1:8791/sgx/txf_vs_twn_live.html` → 看 `spread_signal.json` 心跳是否在 5 分鐘內、`twn_source=mdc`、倉位 state。
3. 確認 4 程序都在（工作管理員看 python 程序，或網頁 8791 有回應 HTTP 200）。

## 5. 異常處理 SOP

| 異常 | 自動處置（軟體層） | 人要做（物理層） |
|---|---|---|
| 監控程式掛掉 | watchdog Telegram 告警＋5 分內重啟（port 8791 守衛） | 看告警；若頻繁重啟（1 小時 >3 次）→ 查硬體/網路/券商；或直接**手動雙擊 `scripts\run_monitor.cmd`** |
| 心跳 stale（程式活但卡住） | watchdog 告警 | 手動重啟（關閉「價差監控」視窗，或跑 `run_monitor.cmd`） |
| 保證金偏低 | margin_check 告警 | 確認券商帳戶可用保證金；必要時入金 |
| 網路斷線 | 重連（指數退避）；>120s 持倉則平倉（實盤才適用） | 查路由器/ISP |
| 電腦重開機 | 登入自動拉起 | 確認已登入、4 程序起來 |
| 券商 API 全面故障 | 告警 | 聯絡券商、確認條件單 |

## 6. 告警通道

- Telegram（`.env` 的 `TELEGRAM_BOT_TOKEN`／`TELEGRAM_CHAT_ID`）。
- 未設定時：程式在結論註明「未通知」，不編造。

## 7. 實盤自動交易

- 目前 **NO-GO**：四週驗收（至 2027-01-15）＋三道鎖（`production`＋`ENABLE_LIVE_TRADING`＋`--confirm-live`）＋人核准。
- 現行 `monitor_spread.py` 是 **PAPER，不下單**。

## 8. 關鍵檔案索引

- 監控邏輯：`src/tw_futures/data/session.py`（時段判斷單一真相）、`scripts/monitor_spread.py`、`scripts/watchdog_spread.py`
- 唯讀採集：`src/tw_futures/monitor/live_capture.py`（Shioaji TXF + MDC TWN/MTWN adapter）、`scripts/capture_spread_live.py`（短窗唯讀 CLI）、`docs/plan/READONLY_CAPTURE_CHECKLIST_2026-12-21.md`
- 架構：`docs/architecture/PROJECT_MAP.md`、`docs/architecture/CODE_MAP.md`（含 12-21 增量）
- 排程：Windows `tw-futures-monitor`、DSH 排程（保證金檢核、日報複核）→ `docs/architecture/AGENT_SCHEDULES.md`
- 價差參數：`config/spread.yaml`
- 帳密/金鑰：`.env`、`spf-twn/config.json`（**永不進 git／記憶**）
