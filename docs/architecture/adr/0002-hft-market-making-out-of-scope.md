# ADR 0002：HFT / 造市只保留架構，不實作

- 狀態：Accepted
- 日期：2026-11-17
- 決策者：專案負責人（個人交易者）

## 背景

量化策略光譜包含：

- 高頻交易 / 造市（微秒～毫秒）
- 中頻統計套利（分鐘～日）
- 低頻量化宏觀 / 因子（週～月）

本專案是個人交易者，不是法人機構。

## 決策

**HFT / 造市策略只保留架構與知識圖譜節點，不進入實作與 paper/live  roadmap。**

不實作：

- FPGA / Kernel Bypass
- Colocation / 微波通訊
- L2/L3 / MBO order book
- Avellaneda-Stoikov / 造市庫存模型
- 微秒級 latency arbitrage
- 交易所造市商資格 / 回饋方案

保留：

- 分層架構概念（data → signal → risk → execution）
- 未來若轉法人或接專業基礎設施，可有清楚的 extension point
- KG 的 `strategy_family` / `infrastructure_tier` concept node

## 理由

1. 個人帳戶沒有 colocation / 交易所特殊連線
2. 硬體、資料、合規成本遠高於個人可承受
3. 造市需要庫存風險、 quoting obligation、交易所資格
4. 本專案的優勢在低頻趨勢、風控、研究治理，不在延遲競賽
5. 把 HFT 放進 backlog 會稀釋低頻研究資源

## 後果

- `gap_hft` 標記為 `out_of_scope`，不是 `pending`
- Research backlog 不再排 HFT/造市
- 文件保留 HFT 架構章節，僅作知識地圖
- 若未來變成法人，需另開 ADR 重新評估

## 替代方向

個人可執行的低頻/中頻研究：

- Carry / roll yield
- CVaR / tail-risk sizing
- Cross-market relative value
- Regime filter
- Execution shortfall（低頻）
