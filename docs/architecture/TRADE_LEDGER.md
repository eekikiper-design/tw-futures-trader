# Trade Ledger：回測轉實際買賣帳

> 日期：2026-11-15 ｜ 版本：0.60.0

## 1. 目的

把 weight-based 回測轉成逐筆 BUY/SELL 持倉帳：

- 股票代號 / 名稱
- 訊號日 / 成交日
- 成交價
- 股數 / 名目金額
- 持有天數
- 出場原因
- 已實現損益

## 2. 假設

- 起始資金：1,000,000 TWD
- 研究用**股票現貨等效部位**，不是實際股票期貨口數
- 成交：下一個交易日 open
- 成本：雙邊各 5 bps
- 停損：12% trailing
- Recovery：50% 部位
- 每日 risk_off 出場

## 3. 輸出

```text
reports/trade_ledger/
  trades_full.csv       # 全部 BUY/SELL
  equity.csv            # 每日權益 / 現金 / 持倉數
  open_positions.csv    # 期末未平倉
  summary.md            # 摘要 + 最近 15 筆
```

## 4. 欄位

| 欄位 | 說明 |
|---|---|
| side | BUY / SELL |
| symbol / name | 股票代號 / 名稱 |
| signal_date | 訊號日（收盤） |
| trade_date | 成交日（下一個 open） |
| price | 成交價 |
| shares | 股數（現貨等效） |
| notional | 名目金額 |
| reason | rebalance_entry / rebalance_exit / trailing_stop |
| entry_date / entry_price | 進場日 / 進場價（SELL 才有） |
| holding_days | 持有日曆天數 |
| realized_pnl | 已實現損益（SELL） |
| return_pct | 報酬率（SELL） |

## 5. 結果摘要

- Buys / Sells：262 / 262
- 已實現損益：+2,906,924 TWD
- 勝率：46.56%
- 平均持有：24.5 天
- 停損出場：105 次
- 期末持倉：0
- 期末權益：3,906,928 TWD
- 總報酬：+290.69%

> 此帳是獨立現金/持股模擬，和 weight-based 回測 +214.8% 不完全相同。
> 差異來自部位 sizing、現金保留、換股方式。

## 6. 指令

```bash
python scripts/trade_ledger.py
```

## 7. 限制

- 不是實際股票期貨口數。
- 沒有契約乘數、保證金、rollover。
- 沒有滑價與部分成交。
- 不建議把此帳當實盤成交明細。
