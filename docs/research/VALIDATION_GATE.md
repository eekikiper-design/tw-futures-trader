# 常規驗證 Gate

> 日期：2026-11-18 ｜ 版本：1.22.0

## 1. 入口

```bash
make validate
# 或
python scripts/validation_suite.py
```

輸出：

```text
reports/validation/validation_report.json
```

## 2. 檢查項目

| 檢查 | 層級 | 說明 |
|---|---|---|
| config | A 每次 | 單一入口 + 跨檔一致 |
| data_health | A 每次 | 資料新鮮度 |
| gap | B 資料 | 契約調整跳空 |
| settlement | B 資料 | 結算價對帳 |
| baseline | B 策略 | 基準績效 sanity |
| stress | C 晉升 | 蒙地卡羅 bootstrap |

## 3. 三層 gate

```text
A 每次：pytest + config + data health
B 候選：PBO/DSR + LOO + 成本敏感 + baseline
C 晉升：蒙地卡羅 + 參數熱力圖 + gap/settlement
```

`make validate` 目前涵蓋 A/B/C 的程式化部分。

## 4. 判定

- 任一 `fail` → 不通過（exit 1）
- `warn` → 記錄但通過（如 settlement 少數 mismatch）

## 4.5 可重現性

每個 experiment 的 `run.json` 現在包含：

```json
{
  "git_commit": "...",
  "data_fingerprint": "..."
}
```

- `git_commit`：程式版本
- `data_fingerprint`：輸入資料 sha256 摘要

工具：`src/tw_futures/research/reproduce.py`

## 5. 使用原則

- 任何策略進正式版本前，必須 `make validate` 通過
- CI 仍跑 `pytest`；`make validate` 是策略/資料 gate
