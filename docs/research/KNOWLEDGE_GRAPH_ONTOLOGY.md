# 量化交易知識圖譜本體（KG Ontology）

> 日期：2026-11-17 ｜ 版本：0.99.0
> 參考文件：
> - [量化交易的經濟與數學架構](https://docs.google.com/document/d/1QZmiySMaoLKAByloDlNkvBxg-RYgSeWCid_M3t33npk/edit)
> - [不同頻率與邏輯的量化策略](https://docs.google.com/document/d/1gzV3E2bkQzoLBT1w-EDYfpZNuLjKAnoMvvhzUvTh9_E/edit)

## 1. 結論

兩份文件**有助於建立知識圖譜的本體骨架**，但不能直接當成專案實驗證據。

正確用法：

```text
文件 → 經濟學/數學 taxonomy → concept nodes
專案實驗 → hypothesis/experiment/result/decision nodes
```

## 2. 六層本體

```text
L0 Economic     alpha source（為何有超額報酬）
L1 Method       math/stat method（用什麼方法）
L2 Strategy     strategy family / instance（具體策略）
L3 Implementation frequency / infrastructure / execution
L4 Evidence     hypothesis / experiment / result / decision
L5 Governance   review / approval / live gate
```

## 3. Node types

| type | 說明 | 範例 |
|---|---|---|
| `alpha_source` | 經濟來源 | risk premia、behavioral、microstructure |
| `method` | 數學/統計方法 | TSMOM、risk parity、PBO/DSR、CVaR |
| `strategy_family` | 策略家族 | trend following、stat arb、market making |
| `frequency_class` | 頻率 | low daily、mid、HFT |
| `infrastructure_tier` | 基礎設施 | Python/SQLite、GPU、FPGA |
| `hypothesis` | 可測試假設 | B1/B2/A1/C2/B6/D1 |
| `experiment` | 實驗 | B1/B2、A1、D1 |
| `result` | 結果 | NO-GO、NEEDS-MORE |
| `decision` | 決策 | archive、conditional |
| `metric` | 驗證指標 | Sharpe、MDD、PBO、DSR、CVaR |
| `gap` | 尚未覆蓋 | carry、cointegration、execution |

## 4. Edge types

- `grounded_in`：策略 → 經濟來源
- `implements`：策略 → 方法
- `belongs_to`：實例 → 策略家族
- `classified_as`：策略 → 頻率
- `runs_on`：策略 → 基礎設施
- `tests`：實驗 → 假設
- `evaluated_on`：實驗 → 指標
- `produced`：實驗 → 結果
- `supports` / `contradicts`：結果 → 假設
- `led_to`：結果 → 決策
- `has_gap`：策略/專案 → 缺口
- `variant_of`：實驗 → 基準

## 5. 目前專案映射

| 專案元素 | 本體定位 |
|---|---|
| multi-market trend ensemble | trend following / low frequency |
| TSMOM 63/126 | time-series momentum |
| Donchian 55/20 | breakout / trend |
| MA 20/60 | trend filter |
| 10% vol target | volatility targeting |
| inverse-vol | risk parity（A1） |
| ATR stop | tail-risk stop（C2, NO-GO） |
| spot flow confirmation | behavioral/microstructure（B6, NO-GO） |
| PBO/DSR | validation method |
| Python + SQLite | low-frequency infrastructure |

目前專案是：

```text
低頻（日線、持有數天到數週）
趨勢/CTA
無 HFT、無 L2 order book、無 FPGA
```

## 6. 文件帶來的缺口

### 經濟層

- carry / roll yield
- term structure / basis
- cross-market relative value
- options VRP
- macro regime
- 法人流/籌碼的經濟解釋

### 方法層

- cointegration / pairs
- PCA / cross-sectional factor
- MVO / Black-Litterman
- Kelly / half-Kelly
- CVaR / EVT
- Almgren-Chriss / TWAP / VWAP

### 基礎設施

- L2/L3 order book
- kdb+ / GPU
- FPGA / colocation

### 證據層

- 文件是一般性理論，沒有台股期貨的直接 OOS 證據
- 不能把「文件說有效」當成「本專案有效」

## 7. 建議研究優先序

### P1：carry / roll yield

- 經濟來源：risk premia / term structure
- 資料：TAIFEX 期貨、roll 日期、遠近月價差
- 頻率：低頻
- 與現有 trend 可能低相關
- 可測：正/逆價差、roll yield、季節性

### P1：CVaR / tail-risk sizing

- 方法：CVaR / EVT
- 資料：現有日報酬
- 不需新資料源
- 可作為 risk overlay，不直接改 alpha

### P2：cross-market relative value

- 方法：cointegration / z-score
- 市場：TX/TF/XIF/GTF
- 風險：容易過擬合、樣本少
- 先做 hypothesis + ex-ante 門檻

### P2：execution shortfall

- 方法：implementation shortfall
- 需要 paper fills / live fills
- 現階段資料不足，先量測 paper 滑價

### 架構保留、不實作（out of scope）

- HFT / market making
- FPGA / colocation
- L2/L3 order book
- 微秒級 latency arbitrage
- 造市商資格 / 回購方案

這些只保留在本體與架構圖，**不列入 backlog、不進入 paper/live**。原因見 ADR 0002。

### 暫緩（未來可評估）

- options VRP
- 更高頻的 cross-market relative value

## 8. 使用原則

1. 文件只產生 concept nodes，不產生 result nodes
2. 每個 concept 要連到可測試 hypothesis
3. 沒有 experiment 的 concept 標 `untested`
4. 不要一次加幾百個節點；先加與專案相關的 20–30 個
5. 每個決策要能回溯到 experiment/result

## 9. HFT / 造市的定位

本專案是個人交易者，不具備：

- colocation
- FPGA / kernel bypass
- 交易所造市資格
- 即時 L2/L3 / MBO 資料
- 24/7 硬體維運團隊

因此 HFT/造市：

```text
架構：保留
知識圖譜：保留 concept node
實作：不做
backlog：不排
live：不接
```

## 10. 結論

> 這兩份文件適合當 **ontology backbone**，特別是「經濟來源 → 方法 → 策略 → 頻率/基礎設施」的分層。
> 但知識圖譜的價值在於把 concept 連到 **可測試 hypothesis 與 experiment**，不是收集名詞。
