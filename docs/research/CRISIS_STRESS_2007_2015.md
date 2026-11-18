> ⚠️ **本文件含 2026-11-18 以前的績效數字，已因全域 1 日 lookahead 失效。**
> 修正後結果見 [LOOKAHEAD_BUG.md](LOOKAHEAD_BUG.md) 與 [CORRECTED_EXPERIMENTS.md](CORRECTED_EXPERIMENTS.md)。

# 2007–2014 危機壓力測試（TX/TF/MTX）

> 日期：2026-11-18 ｜ 版本：1.32.0 ｜ 狀態：壓力測試（非正式策略變更）

## 1. 目的

補 2007–2014 歷史，檢視 trend ensemble 在 2007 高檔反轉與 2008 金融海嘯的表現。**不改 OOS、不重新調參數。**

## 2. 資料

- TAIFEX 2007-01～2014-12（隔離目錄 `data/taifex/raw_history`）
- 連續合約：TX / TF / MTX / TE（`data/taifex/history_index`）
- 策略：multi-lookback trend ensemble，每市場 15% vol、組合 10%、2 bps、roll-adjusted

## 3. 結果

| 區間 | CAGR | Sharpe | MDD |
|---|---:|---:|---:|
| Full 2007–2014 | 10.20% | 1.13 | -7.02% |

分年：

| 年 | 報酬 |
|---|---:|
| 2007 | +9.64% |
| 2008 | +13.77% |
| 2009 | +19.36% |
| 2010 | +7.28% |
| 2011 | +3.40% |
| 2012 | +1.50% |
| 2013 | +17.64% |
| 2014 | +9.10% |

2008 金融海嘯年 MDD **-5.81%**，仍正報酬。

## 4. 解讀

- 趨勢策略在 2008 崩盤靠放空獲利，全年 +13.77%
- 2011–2012 盤整年幾乎無報酬（whipsaw 成本）
- Full Sharpe 1.13 低於 2015–2026 的 2.13，符合「早期趨勢較弱/較震盪」

## 5. 限制

- 只用 TX/TF/MTX 三市場，非正式 TX/TF/XIF/GTF
- XIF/GTF 早期未上市，四市場只能從 2008 後測
- 未做四市場 2008+、未做契約規格歷史修正
- 這是額外壓力測試，不是正式版本變更

## 6. 結論

> 2007–2014 的 TX/TF/MTX trend ensemble 在金融海嘯仍守住 MDD <8%、全年正報酬。
> 但早期 Sharpe 較低，提醒 2015–2026 的高 Sharpe 有 regime 紅利成分。
