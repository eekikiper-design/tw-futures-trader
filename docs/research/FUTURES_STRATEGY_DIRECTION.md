# 期貨策略方向：資料、工具與策略選擇

> 日期：2026-11-15 ｜ 版本：0.63.0

## 1. 資料層完成度

### 全市場 mapping

- 272 檔 as-of 期貨候選
- **245 檔成功對應實際契約**
- 27 檔無實際期貨資料（多為已下市/舊標的）

### 流動性 as-of universe

- 243 檔有 20 日成交量/OI 面板
- 門檻：20 日均量 ≥ 100 口、20 日均 OI ≥ 100 口
- 已產生：
  - `asof_leaders_liquid.csv`
  - `asof_leaders_liquid_2023_2026.csv`

### TAIFEX 官方資料

- 2015–2026 全市場期貨
- 143 個月、369 MB
- 近月連續合約 + OI

## 2. 工具研究（GitHub）

| 用途 | 推薦 | 備註 |
|---|---|---|
| 快數參數掃描 | [vectorbt](https://github.com/polakowo/vectorbt) | Apache-2.0 + Commons Clause；禁商業轉售 |
| 事件驅動驗證 | [backtrader](https://github.com/mementum/backtrader) | GPL-3.0；2024 後停止更新 |
| 組合/價差 | [bt](https://github.com/pmorissette/bt) | MIT |
| 績效報告 | [quantstats](https://github.com/ranaroussi/quantstats) | Apache-2.0 |
| CTA 架構參考 | [pysystemtrade](https://github.com/pst-group/pysystemtrade) | GPL-3.0，只取設計 |
| 趨勢跟隨範例 | [PyTrendFollow](https://github.com/chrism2671/PyTrendFollow) | MIT，2018 後停更 |
| 台灣資料 | [Shioaji](https://github.com/Sinotrade/Shioaji)、[twchips](https://github.com/catcat222222/twchips)、[TWSEMCPServer](https://github.com/twjackysu/TWSEMCPServer) | 授權/維護狀態需注意 |

**建議組合：**

- 研究：vectorbt
- 驗證：backtrader
- 統計：bt + quantstats
- 資料：Shioaji + twchips / TWSEMCPServer
- 架構參考：pysystemtrade

## 3. 策略研究結論

### 趨勢追蹤 / CTA

**證據最強。**

- TSMOM、Donchian、MA 交叉
- 多市場、多 lookback、波動率目標
- 正偏態，危機時常為正
- 成本敏感度中低，日線換手低

來源：

- [AQR Time Series Momentum](https://www.aqr.com/insights/datasets/time-series-momentum-factors-monthly)
- [A Century of Evidence on Trend-Following](https://www.aqr.com/Insights/Research/Journal-Article/A-Century-of-Evidence-on-Trend-Following-Investing)
- [arXiv:1404.3274](https://arxiv.org/abs/1404.3274)

**失效：** 低波動盤整、V 型反轉、訊號擁擠、跳空。

### 均值回歸

- 勝率高，但尾部風險大
- 日內成本極敏感
- 台灣股票期貨 tick 粗、流動性集中
- 只適合限縮窗口 + 限價單

來源：

- [台灣開盤報酬可預測性](https://www.sciencedirect.com/science/article/abs/pii/S105905601200072X)
- [臺指期日內過度反應](https://tpl.ncl.edu.tw/NclService/JournalContentDetail?SysId=A10026925)

### ORB / 日內突破

- 台指期 5 分 K 可驗證
- 但利潤常集中在少數年份
- 滑價 2 tick 就可能由正轉負
- 需先做成本敏感度與 PBO

### Carry / roll

- 台指期僅利率平價 + 除息點數，訊號弱
- 股票期貨除息會調整契約，不能直接套商品 carry

## 4. 選擇的方向

### 核心：TAIEX / MTX 日線趨勢追蹤

理由：

1. 成本最低
2. 流動性最好
3. 學術與業界證據最強
4. 不需要選股，避開股票期貨流動性問題
5. 與目前 defensive overlay 可整合

### 衛星：股票期貨日線輪動

- 只在流動性足夠時交易
- 不使用 5 分 K
- 不把股票期貨當高頻工具

### 暫緩：日內均值回歸 / ORB

- 先過滑價、PBO、成本門檻
- 不作為核心

## 5. 對目前策略的改進

1. 把核心從「股票期貨選股輪動」改成「TAIEX/MTX 趨勢」
2. 股票期貨只作衛星，加流動性 filter
3. 加波動率目標（10–15%）
4. 加 ATR 停損、Donchian/TSMOM 多 lookback
5. 加 walk-forward、Deflated Sharpe、PBO
6. 成本用實際期貨 tick/手續費，不用股票 proxy

## 6. 下一步

1. 建 TAIEX/MTX 日線趨勢 baseline
2. 测 Donchian 20/55、TSMOM 1/3/6 月、MA 20/60
3. 成本 1–2 tick + 手續費
4. Walk-forward / PBO
5. 與 buy-and-hold、目前輪動比較
6. 再決定是否把股票期貨衛星加回來
