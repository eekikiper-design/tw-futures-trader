# 每日 Paper 記錄

## 排程

- 週一～週五 18:40
- 由 Paper Signal Agent 執行
- 只產生/更新 paper 目標單，不下單

## 指令

```bash
../.venv/bin/python scripts/paper_daily.py
```

可補成交價：

```bash
../.venv/bin/python scripts/paper_daily.py --fill-price 36300 --note "paper fill"
```

## 輸出

```text
reports/paper/daily_log.jsonl
reports/paper/daily_log.csv
reports/paper/paper_state.json
```

同一天重跑會更新該日記錄，不會重複。

## 欄位

- asof
- side
- target_weight / actual_weight / weight_error
- contracts
- ref_price / fill_price
- contract_notional_twd
- mode = PAPER_ONLY_NOT_SENT

## 限制

- 不下單
- 未接券商
- 成交價需人工補
- TMF 歷史只到 2024-07
