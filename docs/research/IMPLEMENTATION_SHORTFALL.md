# Implementation Shortfall 量測框架

> 日期：2026-11-18 ｜ 版本：1.21.0

## 1. 定義

```text
shortfall = (成交價 - 參考價) × 方向 × 口數 × 乘數 + 費用
```

- BUY 買貴、SELL 賣便宜 → shortfall 為正（成本）
- 參考價 = 訊號產生時的收盤價（arrival price）

## 2. 模組

```python
from tw_futures.shortfall import shortfall_bps, simulate_fill, scenario_table
```

## 3. 情境表（TMF SELL 1 口，ref 36327）

| 滑價 tick | 衝擊 bp | shortfall bps |
|---:|---:|---:|
| 0 | 0 | 0.00 |
| 0 | 5 | 5.00 |
| 0 | 10 | 10.00 |
| 1 | 0 | 0.28 |
| 1 | 5 | 5.28 |
| 1 | 10 | 10.28 |
| 2 | 0 | 0.55 |
| 2 | 5 | 5.55 |
| 2 | 10 | 10.55 |
| 3 | 0 | 0.83 |
| 3 | 5 | 5.83 |
| 3 | 10 | 10.83 |

## 4. 目前狀態

- 框架與假設表已建立
- 尚未量測真實成交價（需要 Shioaji 模擬成交）
- 目前 paper fill 用 ref_price，shortfall = 0（不代表真實）

## 5. 下一步

- 期貨戶核准後，用 Shioaji 模擬成交記錄真實 fill_price
- 比對回測理論價，計算每筆與累積 shortfall
- 若實測 bps 高於回測假設，回測績效需下修
