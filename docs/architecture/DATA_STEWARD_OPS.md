# Data Steward 與 Ops Monitor

> 日期：2026-11-16 ｜ 版本：0.78.0

## 1. Data Steward

目的：每天確認資料仍可用，不修改資料。

指令：

```bash
python scripts/data_steward.py --asof YYYY-MM-DD
```

檢查：

- TAIEX 最新日期
- TX 期貨連續合約最新日期
- TMF 期貨連續合約最新日期
- 流動性面板最新日期
- as-of 龍頭快照最新日期
- contract mapping 覆蓋（245/272）
- `.env` 存在（不讀內容）

輸出：

```text
reports/data_health/<date>.json
reports/data_health/<date>.md
reports/data_health/latest.json
```

狀態：

- `OK`
- `WARN`
- `CRITICAL`（exit code 1）

閾值：

- TAIEX / 期貨 / 流動性：落後 ≤5 天
- as-of 龍頭：落後 ≤35 天（20 日快照正常會落後）
- mapping 缺 >30 檔 → WARN

## 2. Ops Monitor

目的：看 paper、資料、風控狀態，不修改任何東西。

指令：

```bash
python scripts/ops_monitor.py
```

檢查：

- Data Health 狀態
- paper state 是否存在
- paper 是否可執行
- 權重誤差
- paper 是否過期

輸出：

```text
reports/ops/status.json
reports/ops/daily_report.md
```

狀態：

- `OK`
- `WARN`：例如 1 口造成權重誤差
- `ALERT`：資料 CRITICAL、paper 缺失、不可執行

## 3. 目前狀態

```text
Data Health: OK
Ops Monitor: WARN
Warning: paper_weight_error=-11.47%
Paper: TMF SELL 1 口, PAPER_ONLY_NOT_SENT
```

## 4. 排程

- Data Steward：週一～週五 18:30
- Ops Monitor：週一～週五 18:45

兩者都只讀、不修改資料、不下單。

## 5. 限制

- 尚未接交易所即時資料
- 尚未讀取實際成交
- TMF paper 只有 1 口，權重誤差必然存在
- 沒有 futures account，因此沒有 live execution
