# Red Team 審查 Brief（2026-11-23）

> 生成日期：2026-11-18 ｜ 版本：1.33.0

## 1. 審查範圍（研究實驗）

| # | 實驗 | 目前判定 | 需獨立確認 |
|---|---|---|---|
| 1 | B1 MA 慢線 | NO-GO | 平原、OOS 一次 |
| 2 | B2 TSMOM63=42 | NO-GO | robustness、TX/TF 依賴 |
| 3 | A1 inverse-vol 60 | NEEDS-MORE | 是否值得再測 |
| 4 | B6 現貨 confirmation | NO-GO | threshold 非單調 |
| 5 | C2 ATR 停損 | NO-GO | Sharpe/MDD 變差 |
| 6 | D1 Donchian exit5 | CONDITIONAL | **重點**：PBO 0%、DSR≈1，但 exit5 是事後探索 |
| 7 | E1 Carry/roll yield | NO-GO | 無 alpha |
| 8 | E2 CVaR overlay | NO-GO | 成本/LOO 不穩 |
| 9 | 2007–2014 危機壓力 | 壓力測試 | 非策略變更，僅穩健性 |

## 2. 審查清單（每項）

- lookahead / survivorship
- OOS 是否只跑一次
- 成本、roll、滑價
- 參數平原（非單點）
- leave-one-market-out
- PBO / DSR
- 單一市場/年份依賴
- 可重現性

## 3. 重點問題（D1 exit5）

1. exit5 是預先註冊還是事後探索？
2. 六個 exit 高度相關，PBO 是否偏樂觀？
3. 需要 pre-registered replication 嗎？
4. 若 PASS：建議 replication 方式（TMF / 第二市場，不調參）
5. 若 CONDITIONAL/REJECT：歸檔，不改正式版本

## 4. 輸出

寫入 `docs/research/agent/REVIEWS.md`：

```text
每項 → PASS / CONDITIONAL / REJECT
D1 exit5 → 是否允許進正式版本候選（只能建議）
整體 → 研究方向建議
```

## 5. 不審查（另屬執行/資料）

- Execution failure handling
- Data 資料層完整性
- Shioaji / live 安全

這些由第三方執行/資安審核負責，不在 Red Team 範圍。
