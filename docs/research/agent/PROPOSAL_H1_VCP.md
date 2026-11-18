# G1 Proposal：H1 Stage2 + RS 選股（個股期貨）

> 日期：2026-11-18 ｜ 版本：1.44.0

## 假設
第二階段上升趨勢（Stage2）+ 高相對強度（RS）的個股，後續表現優於等權/大盤。

## 替代因子（單一變數：Stage2+RS 選股）
- Stage2：close > MA150 且 close > MA200 且 MA200 向上
- RS：63 日報酬，全市場排名
- 每月 rebalance，選 top N=20，等權，long-only
- 交易對應個股期貨（continuous adj_close）

## 成功標準（ex-ante）
- OOS Sharpe ≥ 0.6（修正後標準）
- OOS MDD ≥ -15%（long-only）
- 成本 2 bps + 換月；另測 5/10 bps

## 失效情境
- 熊市中 Stage2 少、RS 高仍追高被套
- 個股期貨流動性差，成交失真

## 防護
- 訊號用 t-1（月切換用前一月底）
- as-of universe、流動性 filter
- lookahead-free（修正後 pipeline）
