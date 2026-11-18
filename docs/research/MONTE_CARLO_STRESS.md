> ⚠️ **本文件含 2026-11-18 以前的績效數字，已因全域 1 日 lookahead 失效。**
> 修正後結果見 [LOOKAHEAD_BUG.md](LOOKAHEAD_BUG.md) 與 [CORRECTED_EXPERIMENTS.md](CORRECTED_EXPERIMENTS.md)。

# 蒙地卡羅壓力測試

> 日期：2026-11-18 ｜ 版本：1.20.0
> 對象：multi-market trend ensemble（baseline，2 bps）

## 1. Block bootstrap（full 2015–2026）

- 區塊長度 10 天，2000 次重抽
- Sharpe：
  - median 2.135
  - 5% 1.658
  - 95% 2.613
  - P(Sharpe<0) = 0
- MDD：
  - median -7.86%
  - 5% -11.66%
  - P(MDD < -15%) = 0.65%

解讀：對隨機重抽很穩健，出現負 Sharpe 機率接近 0。

## 2. 壓力情境

| 情境 | CAGR | Sharpe | MDD |
|---|---:|---:|---:|
| baseline | 17.61% | 2.129 | -6.60% |
| 成本 4 bps | 17.30% | 2.095 | -6.69% |
| 每日額外不利滑價 5bp | 6.09% | 0.798 | -8.84% |
| 60 日 vol×2 | 17.38% | 1.929 | -7.84% |

解讀：

- 成本翻倍仍穩健
- vol 倍增仍可承受
- 但**持續每日額外滑價**會大幅侵蝕 Sharpe（2.13 → 0.80）

## 3. 結論

> 策略對隨機與單次衝擊穩健，但對「持續性執行摩擦」敏感。
> 這印證 live 前必須量測 implementation shortfall 與市場衝擊。

## 4. 下一步

1. Implementation shortfall 量測（paper/live 成交價 vs 理論價）
2. 容量/市場衝擊估算（XIF/GTF）
3. baseline 完整 WF + 參數熱力圖
