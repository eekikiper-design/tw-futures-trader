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

---

## 6. 補遺：2026-11-19 ~ 2026-11-22 實驗（本輪 Red Team 重點，freeze gate 卡關對象）

> 原 brief 生成於 2026-11-18，未涵蓋此後實驗。**最新 experiment（11-22 價差套利）尚無
> 獨立 Red Team review**，故 freeze gate 持續鎖定，直到本輪 19:00 審查完成。

| # | 實驗 | 目前判定 | 需獨立確認 |
|---|---|---|---|
| 10 | G1 期現基差套利（日線） | NO-GO + 方法學無效 | 15 分鐘 phantom、成本天花板 |
| 11 | basis 回歸 phantom 驗證（1分K 同步） | edge 為 phantom | 同步 basis 太薄 |
| 12 | G2 期貨配對交易（滾動 beta） | NO-GO | 協整不穩、前視 beta 修正 |
| 13 | 日內 Donchian／雙均線／回踩短線 | NO-GO（多次前視） | 前視 gate 覆核 |
| 14 | FVG 缺口回補（個股期貨） | NO-GO（過擬合） | 成本誤植、2 贏家 6 輸家 |
| 15 | 摩擦成本修正（個股期貨 0.42% vs 0.1%） | 結論級更正 | 影響所有個股期貨回測 |
| 16 | **G3 台指–摩台指 價差套利（EWT/FLTW proxy）** | **未判定（探索值）** | **重點**：ETF 溢折價／匯率 artifact、真實 TWN 期貨版、可重現性（無 run.json） |

### G3 專節（最新、最高優先）

- 探索值：EWT 版 年化 +50.2%／Sharpe 3.09／MDD −8.7%；FLTW 交叉驗證 +44.6%／Sharpe 2.78、PnL 相關 0.723。
- 三大未解：① EWT/FLTW 是美國 ETF proxy（溢折價、追蹤誤差）② 含 USD 匯率曝險 ③ 事後觀察、無 run.json／資料快照。
- 判定預期：若真實 TWN 期貨版與 proxy 版方向一致 → CONDITIONAL（NEEDS-MORE）；
  若背離或 0.05% 成本後消失 → REJECT（ETF artifact）。
- 詳見 `PROPOSAL_G3_SPREAD_ARB.md`。
