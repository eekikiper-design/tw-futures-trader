# MTWN 實盤測試操作清單（海期 SorAPI）

> 目的：用 1 口 MTWN 走一遍 SorAPI 委託流（連線→查詢→下單→成交回報→平倉），驗證海期下單鏈。
> 成本：正常約 NT$200–300，上限抓 NT$3,000。
> 硬約束：**AI 絕不下單**。下單/平倉步驟由使用者（L3）親自執行；AI 只準備清單、讀回報、彙整。

## 前置確認

- [ ] `spf-twn/config.json` 有 SOR 的 host／user／pwd（海期下單帳密）。
- [ ] 海期帳戶已開立（`F002000-2205757`，mkt=10）。
- [ ] 帳戶內有足夠資金（1 口 MTWN 原始保證金 US$1,210，另留緩衝）。

## 步驟

### Step 1｜連線（read-only，安全）

```powershell
cd spf-twn
..\tw-futures-trader\.venv\Scripts\python.exe test_sor_connect.py
```

- 預期：列出海期帳戶（account_id + name + mkt）。
- 若「測試環境」host `218.32.76.112:6003` 連得上，可先用它練連線；正式 host `210.59.255.56:6003` 才下單。

### Step 2｜查未平倉＋確認無部位（read-only，安全）

- 用 `send_task_request("QYOpnPosF", [bkno/ivac/subac])` 查未平倉。
- 確認目前 **MTWN 部位 = 0**（否則先不要測）。

### Step 3｜買 1 口 MTWN（**你執行**）

- `send_order(account_id, "FrfNew", req_fields)`，重點欄位：
  - side = `"B"`（買）
  - 契約 = `MTWN.2612`（近月）
  - price_type = `"L"`（限價）
  - price = 目前 ask（例如 3324.5）
  - qty = `1`
  - exchange = SGX 對應代碼（**待驗證**，見下方「不確定」）
- ⚠️ 這一步由你按確認；AI 不送單。

### Step 4｜確認成交（read-only）

- 讀 `client.all_orders` 的 order report，記錄：
  - `order_id`
  - 成交價、成交口數、成交時間
  - 回報狀態（部分/全成）

### Step 5｜賣 1 口 MTWN 平倉（**你執行**）

- `send_order(account_id, "FrfNew", req_fields)`，side = `"S"`、同契約、qty = 1。

### Step 6｜確認平倉（read-only）

- 再查 `QYOpnPosF`，確認 MTWN 部位歸 0。
- 記錄平倉成交價 + 時間。

### Step 7｜記錄欄位（事後對帳用）

| 欄位 | 值 |
|---|---|
| 契約 | MTWN.2612 |
| 買成交價／時間 | |
| 賣成交價／時間 | |
| 來回滑價 | = (買價 − 賣價) × 4 USD |
| 手續費（券商） | 問營業員或對帳單 |
| order_id（買/賣） | |

## 成本上限

- 正常：滑價 0.75 點 × 4 USD ≈ NT$99 ＋ 手續費 ≈ **NT$200–300**。
- 上限：若買賣間跳 20 點，約 NT$2,600。超過 NT$3,000 就停。

## ⚠️ 不確定（動工前先確認）

1. **SGX 的下單 exchange 代碼**：`PySorConsole.py` 範例是 CBT（美國盤 `MYM.2512`），SGX 富台指的 exchange 代碼要先用 read-only 查詢/測試確認。
2. **order 欄位序**：`req_fields` 是位置式（index 對應欄位），SGX 契約的欄位順序可能跟 CBT 不同，送單前要跟券商確認或先用測試 host 驗證。

## 建議執行順序

1. 先用**測試 host**（若可用）跑 Step 1–2，確認連線＋查詢欄位。
2. 再用**正式 host** 跑 Step 3–7，只下 1 口、買→賣一趟就停。
3. 全程 AI 在旁讀回報、記錄，不下單。
