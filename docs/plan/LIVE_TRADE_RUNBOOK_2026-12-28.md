# 實盤下單流程紀錄（2026-12-28 首次實盤對沖）

> 用途：**記錄實際下單的每一步＋踩過的坑**，避免下次重犯。這是「照做就能下單」的操作紀錄。

---

## 一、今天完成的交易

| 階段 | 動作 | 結果 |
|---|---|---|
| SOP 驗證 | 買 1 MTWN.2701 @3157 → 賣 @3156.75 | ✅ 來回 −US$1（純成本），全鏈路無 8042/99QB |
| 實盤對沖 | 買 2 TWN.2701 @3164（國外多）＋ 賣 1 TXFA7 @37828（國內空） | ✅ 兩腿成立，做空價差 |

---

## 二、兩腿的下單方式（照抄即可）

### 國外腿（SOR，富台指）

```
cd spf-twn
..\tw-futures-trader\.venv\Scripts\python.exe test_sor_order.py --env prod --side B --contract TWN.2701 --price <即時ask> --qty 2 --confirm
```

- 簽章**自動**（`PySorCertHandler.py` → `sign_helper.exe` 的 .NET 替代），不用手動。
- 平倉改 `--side S`、`--price <即時bid>`。
- **先國外（難成交）後國內（流動好）**，降低單腿曝險。
- 下單後等 30-60 秒再查回報（`test_sor_status.py` 或重連讀 `get_field("OrderSt"/"LastMessage"/"CumQty")`）。

### 國內腿（Shioaji，台指期）

```
cd tw-futures-trader
.\.venv\Scripts\python.exe scripts\txf_sell_1.py
```

- **必須先 `api.activate_ca(ca_path, ca_passwd)`**——漏了會回 `CaError: CA not activated`。
- Snapshot 的欄位：**bid = `buy_price`**、ask = `sell_price`（不是 bid_price/ask_price）。
- 平倉改 script 的 `action=sj.Action.Buy`（或另寫反向腳本）。

---

## 三、踩過的坑（下次別再犯）

| 坑 | 現象 | 解法 |
|---|---|---|
| 漏 activate_ca | `CaError: CA not activated for: P120999583` | login 後先 `api.activate_ca(ca_path=SJ_CA_PATH, ca_passwd=SJ_CA_PASSWD)`（舊版 API 要加 `person_id`） |
| Snapshot 欄位名 | `無 bid 報價` | 用 `snap.buy_price`（bid）／`snap.sell_price`（ask） |
| 方向搞反 | Z=+4.7 想做多 spread | Z>0 = TXF 相對貴 → **做空 spread = 台指空＋富台多** |
| 保證金誤判 | 合併看夠、國外腿其實不足 | `margin_check.py --sor` 分開查 QBal（國內）＋QBalF（國外） |
| 契約月太近 | 剩 2 天到期被迫換月 | 持倉數日 → 用次月（如 2701），快進快出才用近月 |
| 夜盤深度薄 | ask 只剩 1 口 | 下單前重讀 `data/sgx/twn_depth.json`，>5bp 價差暫緩 |

---

## 四、持倉基準（做空價差）

| 項目 | 值 |
|---|---|
| 進場 spread | ln(37828)−ln(3164)−0.25·ln(FX) ≈ **1.6067** |
| 停損（−3% 價差） | spread 到 ≈ **1.6367** → 平倉認賠 |
| 出場目標 | Z 收斂到 **2** → 平倉 |
| 腿 | 2 TWN.2701 多 ＋ 1 TXFA7 空 |

---

## 五、成交難易度（2026-12-28 夜盤實測）

| 商品 | bid 深度 | 平倉難易 |
|---|---|---|
| **TWN.2701（大合約）** | **bid ×1**（僅 1 口） | ⚠️ 賣 2 口會部分成交，第 2 口要往下追價＝滑價 |
| MTWN.2701（微合約） | bid ×10 | ✅ 深，8 口易成交 |
| TXFA7（台指期） | 流動佳 | ✅ 1 口易成交 |

**結論**：大合約 TWN 是流動性瓶頸——夜盤深度極薄。**策略可行性啟示**：對沖腿優先考慮「MTWN 微合約（1:18）」而非「大合約 TWN（1:2）」，因為微合約深度更好、滑價更小；但微合約口數多、手續費累計較高，需兩相權衡。這個要帶回回測的「成交率/滑價」模型（`replay_multi_leg.py`）驗證。

## 六、對帳帳本

- `reports/paper/live_hedge_journal.json`：記錄進場（2 TWN @3164＋1 TXF @37828）、出場、P&L、滑價、費用，供策略可行性回饋。
- 平倉後由 `live_hedge_auto_exit.py` 補出場資訊＋算 P&L。

## 七、相關檔案

- 下單：`spf-twn/test_sor_order.py`（國外）、`spf-twn/close_twn.py`（國外平倉，部分成交補單）、`scripts/txf_sell_1.py`/`txf_buy_1.py`（國內）。
- 自動出場：`scripts/live_hedge_auto_exit.py`（L1，已授權）。
- 監控：`scripts/monitor_spread.py`（Z/spread）、`margin_check.py --sor`（雙腿保證金）。
- 憑證：`.env` 的 `SJ_CA_PATH`/`SJ_CA_PASSWD`（國內）、`spf-twn/config.json`（國外）。
- 完整 API 規格：`docs/plan/SOR_API_USAGE_MANUAL.md`。
