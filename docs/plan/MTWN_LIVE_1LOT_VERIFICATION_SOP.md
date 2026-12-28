# 1 口 MTWN 實單驗證 SOP（首筆海期實盤）

> 建立：2026-12-28 ｜ 目的：以 **1 口微型富台指（MTWN）完整來回（開倉→成交→平倉→對帳）** 驗證整條海期鏈路：簽章（8042 是否已解）→ 下單 → 成交 → 平倉 → 權益對帳。
> 角色：**L3 人**逐字核准下單指令；**L2 AI** 只準備指令、盯回報、記錄——絕不自行下單。
> 時機：**券商回覆 99QB 交易額度已開通之後**；盤中（08:45–13:45／15:00–05:00）執行，人必須在場。

---

## 0. 前置檢查（缺一不做）

| # | 檢查 | 指令／確認 | 通過標準 |
|---|---|---|---|
| 1 | 99QB 額度已開通 | 問營業員確認 | 券商明確回覆「已開通」 |
| 2 | 國外保證金足夠 | `margin_check.py --sor` 的 QBalF | DBALN ≥ NT$50,000（1 口原始 ≈ 4 萬＋緩衝） |
| 3 | 盤中、人值守 | 看時鐘 | 交易時段內、使用者在電腦前 |
| 4 | 契約月 | 看 `data/sgx/mtwn_depth.json` 的近月 | 用有深度的那個月（換月時近月會變） |

## 1. 步驟總覽

```
0 前置檢查 → 1 dry-run 展示欄位 → 2 使用者核准買單 →
3 限價買進（吃 ask → 立即成交）→ 4 確認成交回報 →
5 使用者核准平倉 → 6 限價賣出（吃 bid → 立即平倉）→
7 確認平倉回報 → 8 對帳（QBalF＋QHOIF＋P&L）→ 9 記錄
```

## 2. 逐步指令

工作目錄 `spf-twn`，用 `.venv` 的 python（`..\tw-futures-trader\.venv\Scripts\python.exe`）。

### 步驟 1：dry-run（不送單，先看欄位）

```
..\tw-futures-trader\.venv\Scripts\python.exe test_sor_order.py --env prod --side B --price <市場價> --contract MTWN.<近月>
```

（無 `--confirm` = 只印欄位不下單；檢查 side/contract/qty=1/price/exchange=SMX。）

### 步驟 3：買進（吃 ask，成交快）

- 價位 = **ask 價 +1 tick（0.25）**，確保立即成交。
- 使用者逐字核准後執行：

```
..\tw-futures-trader\.venv\Scripts\python.exe test_sor_order.py --env prod --side B --price <ask+0.25> --contract MTWN.<近月> --confirm
```

- **下單後立刻**連線盯回報（同 session 的 `test_sor_status.py` 邏輯）：看 `OrderSt` 與 `LastMessage`。
  - `LastMessage` 含 **8042** → 簽章仍擋，記錄後停止（訂單已被拒，無部位）。
  - `LastMessage` 含 **99QB** → 額度未開，記錄後停止。
  - 無錯誤訊息、`OrderSt` 正常且有成交 → 進入步驟 4。

### 步驟 4：確認成交

```
QYOpnPosF 查未平倉 → 有 1 口 MTWN 部位（COMNO/COMYM/PRICE 有值）
```

### 步驟 6：平倉（吃 bid）

- 價位 = **bid 價 −1 tick（0.25）**，確保立即平倉。
- 使用者逐字核准後執行：

```
..\tw-futures-trader\.venv\Scripts\python.exe test_sor_order.py --env prod --side S --price <bid-0.25> --contract MTWN.<近月> --confirm
```

### 步驟 7-8：確認平倉＋對帳

1. `QYOpnPosF` → 部位歸零。
2. `QHOIF`（歷史沖銷）→ 有本日平倉紀錄（成交價×2）。
3. `margin_check.py --sor` 的 QBalF → 權益回到接近出發值（差手續費＋P&L）。
4. 算 P&L：`(賣價 − 買價) × 4（乘數）× 1（口）`，與 QHOIF 對照。

## 3. 風險控制

| 風險 | 控制 |
|---|---|
| 平倉下不出去（8042/99QB 復發） | 持倉僅 1 口（名目 ~NT$42萬），波動 ±2% ≈ ±NT$8,400；**立即打營業員電話人工平倉** |
| 買進後立刻大跌 | 同上：1 口規模小；若無法平倉，掛遠價停損單＋通知營業員 |
| 換月（MTWN.2612 → 2701） | 執行前看深度檔的近月；用流動性高的月 |
| 額度不足擋住第二筆 | 先問營業員每日額度筆數；本 SOP 只需 2 筆（買＋賣） |

## 4. 執行後記錄

- 寫入 `spf-twn/docs/海期簽章問題紀錄.md`：8042 是否再現、成交與平倉的完整回報、P&L、對帳結果。
- 更新 `CURRENT_STATE.md` 的簽章狀態（通過／仍擋）。

## 5. 完成判準

✅ **全部通過**＝（1）買單成交、（2）平倉成交、（3）兩筆回報無 8042/99QB、（4）QBalF 權益對得上 → 海期鏈路正式可用，可進入「C 券商運維驗收」。
❌ **任一 8042/99QB**＝記錄後停止，依錯誤碼處理（8042 等驗章規格、99QB 等券商開額度）。
