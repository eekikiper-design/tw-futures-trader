# PAPER 日報架構（價差套利）

> 2026-12-15｜PAPER 階段，日盤已重開（MDC 即時報價）
> 用途：把「昨天晚上+今天白天」發生的事，整理成主管（人）08:00 掃一眼就能判斷「正常/異常」的日報。
> 對應：[FUNCTIONAL_ARCHITECTURE §6 訊息分級](../architecture/FUNCTIONAL_ARCHITECTURE.md)、[AGENT_SCHEDULES](../architecture/AGENT_SCHEDULES.md)

---

## 一、日報的定位

| 面向 | 說明 |
|---|---|
| 產出 | `reports/daily/YYYY-MM-DD.md`（完整日報）＋ 每日 08:00 Telegram 摘要（`daily_summary.py`，已有） |
| 讀者 | 人（主管）；AI 也讀同一份當「記憶」 |
| 頻率 | 每個交易日一份；盤中另每小時一次「執行監督」快照 |
| 狀態燈 | 🟢 正常／🟡 注意／🔴 異常（開頭一句話，主管 3 秒內要能判斷） |

---

## 二、日報架構（七段）

```markdown
# 價差 Paper 日報 — 2026-12-16（三）

## 0. 一句話摘要
🟢 正常｜夜盤 3 訊號、0 成交、累計 +1.2%、MDC 連線穩定

## 1. 市場與價差
| 項目 | 日盤 08:45–13:45 | 夜盤 15:00–05:00 |
|---|---|---|
| 台指期 TXF | 開 36,210 高 36,300 低 36,100 收 36,250 | … |
| 富台指 TWN | 3,075 → 3,090 | … |
| 價差(spread) | 1.5912 ~ 1.5930 | … |
| Z-score | 高 +1.2 低 -0.4 收 +0.3 | … |
| USD/TWD | 33.11 | 33.12 |

## 2. 訊號與交易
- 訊號觸發：接近門檻 2 次、進場 1 次、出場 0 次
- 交易明細：
| # | 進場時間 | 出場時間 | 方向 | 進場Z | 出場Z | P&L | 原因 |
|---|---|---|---|---|---|---|---|
| 1 | 12-15 21:30 | — | 空 | +2.61 | — | (持倉) | Z>2.5 |

## 3. 部位與損益
- 目前部位：🔴 做空價差（進場 Z=+2.61、價差 1.5940、進場 12-15 21:30）
- 未實現損益：-0.3%｜距停損 2.4%
- 累計：5 筆｜勝率 80%｜累計 +1.2%｜MDD -0.6%

## 4. 風控與執行品質（supervise_spread）
✅ 方向正確、平倉合理、無異常停損
（或）⚠️ 12-15 22:10 建倉方向與 Z 符號不符 → 見 §6

## 5. 資料品質
- MDC 富台指：✅ 連線穩定，tick 年齡 <2s，來源 mdc（非估算）
- Shioaji 台指期：✅ bid/ask 正常
- 缺 bar / 凍結：0 次｜watchdog 心跳：正常

## 6. AI 監管摘要
- 監看窗：21:00 WATCH_ON（|Z|>2.0）→ 21:30 進場 → 監看中
- 告警：S1 ×2（進場、WATCH_ON）
- 異常：無（或列舉 + 建議）

## 7. 待辦（給人）
- [ ] （異常時）確認是否停線
- [ ] 明日重點：夜盤 05:00 收盤前平倉
```

---

## 三、每一段「資料從哪來」（資料源對照）

| 段 | 資料源 | 現況 |
|---|---|---|
| 0 摘要 | `reports/paper/paper_summary.json` + `signal.json` | ✅ 有資料源 |
| 1 市場價差 | `data/sgx/spread_monitor.csv`（每分鐘流水）＋ `usdtwd_daily.csv` | ✅ 有資料源 |
| 2 訊號交易 | `reports/paper/paper_trades.csv` + `signal.json` | ✅ 有資料源 |
| 3 部位損益 | `data/sgx/position.json` + `paper_summary.json` | ✅ 有資料源 |
| 4 風控執行 | `scripts/supervise_spread.py`（每小時跑，exit 0/1） | ✅ 有腳本 |
| 5 資料品質 | `signal.json`（`twn_source`/心跳）＋ `data/sgx/monitor.log`、`watchdog_spread.log` | 🔶 需彙整 |
| 6 AI 監管 | `signal.json`（`pre_alert`）＋ Telegram 訊息紀錄 | 🔶 需子代理 |
| 7 待辦 | 由 AI 依 §4–§6 自動列 | ⬜ 待建 |

---

## 四、資訊「定期產生」與「子代理監控」分工

| 頻率 | 誰 | 動作 | 產出 |
|---|---|---|---|
| 每 5 分鐘 | watchdog_spread（腳本） | 檢查 `signal.json` 心跳；停滯 >5 分 → Telegram | S0/S1 告警 |
| 每小時 | supervise_spread（腳本） | 執行監督（方向/平倉/停損頻率），異常 exit 1 | §4 內容 |
| 每日 08:00 | daily_summary（腳本，已有） | 一句話摘要 → Telegram | §0 摘要 |
| 每日 08:00 | **日報產生器（待建）** | 彙整 §1–§6 → `reports/daily/*.md` | 完整日報 |
| 每日 08:00 | DSH 子代理（Data Steward / Ops / Risk） | 讀日報 + 原始檔，確認無異常、寫 `reports/agent/` | §6/§7 |
| 每週一 18:00 | DSH 子代理（Research / Red Team） | 週回顧 + 參數檢討 | 週報 |

> 子代理（DSH）讀的是**同一份日報 + 原始資料**，只「確認/回報」，不下單、不改參數（對應 FUNCTIONAL §3.3 的 L2 權限）。

---

## 五、下一步（要做的東西）

1. **日報產生器** `scripts/daily_report.py`：讀 §三 的資料源 → 產 `reports/daily/YYYY-MM-DD.md`（照 §二 模板）。
2. **子代理排程**：DSH 排程讀日報 → 寫 `reports/agent/`（沿用 AGENT_SCHEDULES 的 Data Steward/Ops/Risk/Paper）。
3. **監控網頁**已備（`txf_vs_twn_live.html`）；日報可加連結。

先做哪個？我建議先做 **1（日報產生器）**，它是「子代理有東西可讀」的前提。

---

## 六、複核、強制回饋與手機通知（補：子代理不能只「讀」）

> 問題：子代理若只「讀報告」，報告錯了它也照讀、照報，等於沒有品質把關。
> 解法：加一道**強制複核 gate**——用「獨立渠道」重新驗算，發現偏差就**預警 + 強制改善**，不能靜默通過。

### 6.1 雙軌複核（子代理不信任報告，自己重算）

複核子代理拿到報告後，**不採信報告的數字**，而是從「原始資料」用另一條路徑重算，逐項對：

| 報告欄位 | 報告來源（第一軌） | 複核用獨立渠道（第二軌） |
|---|---|---|
| Z-score／價差 | `spread_monitor.csv` | 重讀 TXF/TWN 1 分 K CSV，重算 ln 價差 + Z |
| 累計 P&L／勝率 | `paper_summary.json` | 重讀 `paper_trades.csv`，逐筆重算 |
| 目前部位 | `position.json` | 對照 `signal.json.position` + `paper_trades.csv` 末筆 |
| 資料品質 | `signal.json` | 直接查 `quote.json` 新鮮度 + `monitor.log` 錯誤數 |
| 執行品質 | `supervise_spread` 輸出 | 重跑 `supervise_spread.py` 對方向/平倉 |

> 關鍵：**兩軌用不同程式路徑**（一個是報告產生器、一個是複核腳本），才叫「不同渠道」，否則只是自己複製貼上。

### 6.2 複核結果（gate 輸出）

產出 `reports/daily/YYYY-MM-DD.review.json`：

```json
{
  "date": "2026-12-16",
  "status": "pass",
  "checks": [
    {"item": "Z-score",   "report": 0.85, "recomputed": 0.85, "delta": 0.0,  "result": "pass"},
    {"item": "cum_pnl",   "report": 1.20, "recomputed": 1.15, "delta": 0.05, "result": "warn"}
  ],
  "issues": ["累計 P&L 偏差 0.05%：paper_summary.json 未含最後一筆"]
}
```

### 6.3 強制回饋／預警（gate 不過就擋，不靜默）

| status | 動作 | 通知（手機 Telegram） |
|---|---|---|
| 🟢 `pass` | 報告定稿、發布 | S2「複核通過」 |
| 🟡 `warn` | 偏差在容許帶內，**但自動觸發改善**：定位原因 → 修正 → 重跑複核 | S1「有小偏差，已自動修/待修」 |
| 🔴 `fail` | **報告不發布**，凍結為「待複核」，列入待辦直到修好 | **S0 立即 push** |

### 6.4 改善迴路（不是「標記完就結束」）

1. 每個 `warn/fail` → 產出一個**修正動作**（修產生器 / 補資料 / 修計算公式）。
2. 每個修正 → 變成一個 **deterministic check**（寫進 `verify_report.py` 或測試），下次自動擋——對應 `.dsh/skills/hard-constraints` 的「每次糾錯變成一個檢查」。
3. 修不好 → **升級人（S0）+ 記為已知問題**，不得靜默吞掉。

### 6.5 手機通知（Telegram，通道已存在）

| 級別 | 內容 | 時效 | 手機表現 |
|---|---|---|---|
| **S0** | 複核 fail、斷線>60s、margin、執行偏離 | 立即 | 推送（可加鈴聲） |
| **S1** | 進/出場訊號、WATCH_ON、複核 warn | <1 分 | 推送 |
| **S2** | 每日摘要、複核 pass、對帳 | 每日 08:00 | 推送（靜默） |

> 通道就是既有的 Telegram（`notify.py` / `daily_summary.py` 已接 `TELEGRAM_BOT_TOKEN`）。
> 手機裝 Telegram、加入你的 bot 即收到；不需新開發。

### 6.6 落地方式（分兩層，先確定性後 AI）

```
verify_report.py（確定性腳本）
  └ 從原始資料重算 → 輸出 review.json（pass/warn/fail）
複核子代理（LLM）
  └ 讀 review.json + 報告 → 解釋偏差 → 提改善（PR）或升級人 → 發 Telegram
```

> 先寫「確定性複核腳本」，再讓 LLM 子代理「解讀 + 改善」。這樣複核本身不靠 AI 自覺，
> AI 只做「解釋與修復」，符合 FUNCTIONAL_ARCHITECTURE 的 L2 定位（觀察→對帳→診斷→改善）。

### 6.7 待建清單（對應 §五）

1. `scripts/daily_report.py`（報告產生器）
2. `scripts/verify_report.py`（複核腳本，第二軌重算 + 輸出 review.json）
3. DSH 子代理排程：讀 review.json → 解讀/改善/通知
4. Telegram 分級路由（S0/S1/S2，`alerts.py`）
