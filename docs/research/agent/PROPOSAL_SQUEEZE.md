# G1 Proposal：波動壓縮突破（Volatility Squeeze Breakout）

> 日期：2026-11-18 ｜ 版本：1.40.0

## 假設

波動率被壓縮到低檔後，容易出現方向性突破（放量/大行情前的收斂）。
在壓縮狀態下的突破，比一般突破更有延續性。

## 原始因子 → 替代因子

- 原始：波動壓縮 + 突破
- 替代：
  - squeeze：20 日收盤價 std 落在過去 120 日的低 20% 分位
  - 突破：close[t-1] 突破前 20 日最高/最低（shift 1，無前視）
  - 出場：反向 10 日突破

## 成功標準（ex-ante）

- OOS Sharpe ≥ baseline +0.15（baseline 修正後 ≈0.48 → ≥0.63）
- OOS MDD 不劣於 baseline 超過 1pp（≥ -11%）
- 成本 2 bps；另測 5/10 bps
- leave-one-market-out 不崩

## 成本

2 bps；roll-adjusted。

## 失效情境

- 假突破頻繁（squeeze 後仍盤整）
- 波動壓縮在趨勢中反覆出現，交易次數過多、成本侵蝕

## 過擬合風險

- q=20%、entry 20、exit 10 是起始值，只測一次
- 只改單一變數（squeeze filter on/off）
