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
