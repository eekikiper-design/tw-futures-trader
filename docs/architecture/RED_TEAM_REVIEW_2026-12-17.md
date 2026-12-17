# 紅隊複核報告（Red Team Review）

> 日期：2026-12-17 ｜ 審查者：獨立子代理（對抗式 Red Team 視角）
> 範圍：下單、legging、風控、帳務、時區、價差數學（10 個核心檔案 + 交叉核對 models/ledger/contracts/constants/security/kill_switch）
> 結論：**❌ 不能上實盤**（7 個 🔴 阻斷 + 15 個 🟡 + 8 個 💡）

---

## 一句總評

下單層存在多條「單邊曝險（legging）防護失效」與「風控 fail-open」路徑。第二腿只要以非 `OrderRejected` 型態失敗，第一腿就裸露；保證金/帳務查詢失敗會靜默降級到錯誤的本地權益；「最底層硬風控」實際上只擋 kill switch 與單筆口數。

---

## 🔴 Required（必須修才能上實盤）

| # | 檔案:行 | 問題 | 風險 |
|---|---|---|---|
| 1 | `spread_broker.py:70` | legging 只攔 `OrderRejected`，其他例外（連線斷/SDK 錯/ValueError）讓第一腿裸露 | 單邊曝險 1 口 TXF |
| 2 | `spread_broker.py:73-75,90-102` | 回沖失敗被當成功（忽略回傳值）；回沖用「原始口數」而非「實際成交口數」 | 該平不平／多平、超沖 |
| 3 | `shioaji.py:701-744` | 不驗證成交口數==下單口數，部分成交靜默破壞 1:18 對沖比率 | 8 口 TWN 單邊 |
| 4 | `shioaji.py:616-637` | 逾時取消失敗未驗證，可能留「幽靈單」日後成交 | 錯單 + 對帳失真 |
| 5 | `shioaji.py:648-657` | 「最底層硬風控」只擋 kill switch + 單筆口數，不擋保證金/部位/時段/日虧 | 風控 fail-open |
| 6 | `shioaji.py:549-563` | 保證金/帳務失敗靜默回退到錯誤權益（config 起始值 + 進程內 realized，重啟歸零） | 用假數字放行下單 |
| 7 | `monitor_spread.py` 等多處 | 時區混用（naive `datetime.now()` vs broker 層 tz-aware），換 UTC 主機就錯位 | 錯誤時段下單 |

---

## 🟡 Nit（建議修，含需人工確認）

| # | 檔案:行 | 問題 |
|---|---|---|
| 1 | `shioaji.py:621` | `final_states` 用 `"PartFilled"`，Shioaji 枚舉極可能 `"PartiallyFilled"`（**需確認**） |
| 2 | `shioaji.py:778-780` | `sync_positions` 方向解析 `"Sell" in direction` 且空字串當多頭 → 該平倉變加碼 |
| 3 | `shioaji.py:118` | CA 憑證啟用失敗例外未 `redact_secrets`，`ca_passwd` 未遮罩 |
| 4 | `shioaji_quote.py:51-54` | 登入不遮罩、無 `force_refresh`、無 try/except → daemon 啟動前崩潰 |
| 5 | `monitor_spread.py:62-67,70-72` | `position.json` 非原子寫入 + 讀取錯誤一律回 flat → 持倉被靜默清空 |
| 6 | `monitor_spread.py:254-259` | 持倉中報價/匯率缺失直接 return → 停損/回歸停擺 |
| 7 | `signal.py:25-26` | `compute_spread` 未防 `std==0`/NaN/`log(≤0)` → 訊號靜默失效 |
| 8 | `signal.py:62-65` | 持倉狀態但 `entry` 缺值 → 回歸與停損同時失效（永不離場） |
| 9 | `session.py` vs `constants.py` | 夜盤定義 15:00 vs 17:25 不一致（**需確認** 15:00-17:25 流動性） |
| 10 | `shioaji_quote.py:33` | TWN 回退符號寫死 2026 契約（到期後回退失效） |
| 11 | `shioaji_quote.py:59-69` | 近月選擇 `txf or cands[0]` 可能選到已到期契約（**需確認**回傳順序） |
| 12 | `fx.py:64` | 快取新鮮度 ≤1 天，週末/連假後用 3 天舊匯率（回退無告警） |
| 13 | `config.py:359-360` | 允許 `simulation=False` 且 `production=False` → 連正式端點但 CA 檢查被跳過 |
| 14 | `config.py:205-206` | `max_position_contracts=3`/`max_order_contracts=10` 與 18 口 TWN 腿衝突（**需確認**） |
| 15 | `paper.py:98-99` | `ref_price=0.0` 與 PaperBroker 衝突 → paper 模式接 SpreadBroker 就掛 |

---

## 💡 Optional（可選）

- `shioaji.py:224` `_to_datetime` 對 naive 值直接貼 TAIPEI（不轉換）。
- `shioaji.py:667` `age = now - book.ts` 時鐘倒退（負 age）仍視為有效。
- `monitor_spread.py:50-51` `TXF_NOTIONAL`/`MARGIN_TWD` 寫死指數 45000。
- `monitor_spread.py:129-142` `send_telegram` 失敗無重試/告警。
- `security.py:12` `redact_secrets` 對 <8 字元 secret 不遮罩、只精確取代。
- `kill_switch.py:10` kill switch 檔名用相對路徑（依 CWD）。
- `shioaji_quote.py:73` bid/ask 未同步檢查長度（單邊空檔 IndexError）。
- `monitor_spread.py:358-370` CSV/JSON 多進程併發寫無鎖。

---

## 修復優先序（建議）

1. **🔴 1-4**：legging / 成交口數 / 取消確認（直接錯單路徑）→ 補「部分成交」「回沖失敗」「幽靈單」測試。
2. **🔴 5-6**：風控下沉 broker 層 + 帳務 fail-closed。
3. **🔴 7**：時區統一 tz-aware。
4. **🟡**：先查證 4 個「需人工確認」再修。
5. **💡**：有空再清。

---

## 驗證方式（使用者建議：用更接近實盤的測試確認輕重）

> 2026-12-17 使用者提出：若有測試，可以做「更接近實盤的場景」來確認問題輕重。

建議補的測試（對應 🔴）：
- `test_legging_non_rejected_exception`：第二腿拋非 `OrderRejected` → 第一腿仍被回沖。
- `test_legging_partial_fill`：第一腿部分成交 → 回沖用「實際成交口數」。
- `test_ratio_invariant`：成交後 `fill1.qty * ratio != fill2.qty` → 觸發回沖。
- `test_cancel_timeout_ghost`：取消逾時未確認 → 阻斷 + 人工介入。
- `test_margin_stale_blocks`：帳務 stale → 拒絕新倉。
- `test_tz_aware`：UTC 主機環境下日夜盤判斷仍正確。

---

## 檔案

- 本報告：`docs/architecture/RED_TEAM_REVIEW_2026-12-17.md`
- 待辦追蹤：見 `docs/plan/TODO.md` 的「紅隊複核待修」章節。
