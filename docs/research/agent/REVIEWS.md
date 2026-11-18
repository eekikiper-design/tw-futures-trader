# Research Reviews

## 2026-11-16 B1/B2

- 審查者：self-review（尚未獨立 subagent）
- [x] 事前假設與門檻
- [x] 單一變數（MA 與 TSMOM 分開）
- [x] shift 1 日
- [x] OOS 只跑一次
- [x] 成本/roll
- [ ] leave-one-market-out
- [ ] 10 bps 成本
- [ ] PBO/DSR
- 判定：B1 NO-GO；B2 NEEDS-MORE

## 2026-11-16 B2=42 robustness

- 審查者：self-review
- [x] 成本 2/5/10
- [x] leave-one-market-out
- [x] 分年
- [ ] PBO/DSR
- 判定：NO-GO
- 理由：未達 +0.15、TX/TF 依賴

## 2026-11-16 A1 inverse-vol

- 審查者：self-review
- [x] 單一變數（權重）
- [x] OOS 一次
- [x] 成本 2/5/10
- [x] leave-one-out
- [ ] PBO/DSR
- 判定：NEEDS-MORE

## 2026-11-16 B6 spot confirmation

- 審查者：self-review
- [x] 單一 filter 變數
- [x] OOS 一次
- [x] threshold 鄰近
- [ ] 成本 5/10 bps
- [ ] PBO/DSR
- 判定：NO-GO
- 理由：非單調、報酬下降、現貨資料非全市場

## 2026-11-16 C2 ATR stop

- 審查者：self-review
- [x] 單一 overlay
- [x] OOS 一次
- [ ] 成本 5/10
- [ ] PBO/DSR
- 判定：REJECT
- 理由：Sharpe 下降、MDD 變大

## 2026-11-16 D1 Donchian exit

- 審查者：self-review
- [x] 預先註冊值 10/30/40
- [x] OOS 一次
- [x] 成本 5/10
- [x] leave-one-out（exit5）
- [ ] PBO/DSR
- 判定：CONDITIONAL / NEEDS-MORE
- 風險：exit5 是事後探索值、無平原

## 2026-11-16 D1 exit5 PBO/DSR

- 審查者：self-review
- [x] walk-forward 四折
- [x] PBO/DSR
- [ ] 獨立 Red Team
- [ ] pre-registered replication
- 判定：CONDITIONAL
- 風險：exit5 是事後探索值；PBO 可能因高度相關而偏樂觀

## 2026-11-18 提前審查

> 審查者：red-team（獨立 subagent）
> 範圍：B1 / B2 / A1 / B6 / C2 / D1 / E1 / E2 + 2007–2014 危機壓力
> 方法：逐檔比對 FINDINGS / DECISIONS / KNOWLEDGE_GRAPH 與 `reports/agent_research/*/metrics.csv`、`scripts/*.py` 原始碼，並以現有 `data/taifex` 資料重跑驗證。

### 重大發現（全域，先於逐項判定）

1. **1 日 lookahead（前視偏差）確實存在，污染所有實驗與 baseline。**
   - `src/tw_futures/research/trend.py`：`tsmom_positions`、`ma_positions` 都用當日 `close[t]` 算訊號；`donchian_positions` 的 rolling 窗雖有 `.shift(1)`，但進場/出場仍以 `close[t]` 比較 → 訊號在收盤才知道。
   - `portfolio_returns`（及 scripts 內各 `portfolio()`）以 `pos[t] * ret[t]` 結算，其中 `ret[t] = close[t]/close[t-1]-1` 是當日報酬，而 `pos[t]` 用到 `close[t]` → 用「當日收盤才知的訊號」去賺「當日報酬」= 前視。
   - 文件宣稱「訊號 shift 1 日」與程式不符：ensemble/portfolio 路徑**未**對訊號 `shift(1)`（僅 `trend_ensemble.py` 的個別 component 路徑有 `sig.shift(1)`，兩者不一致）。
   - **實證**（重跑 baseline exit20，`pos*ret` vs `pos.shift(1)*ret`）：
     - Full Sharpe 2.13 → **0.75**；OOS Sharpe 1.98 → **0.45**；OOS CAGR 16.3% → 3.3%；Full MDD -6.6% → **-12.9%**。
   - 結論：目前所有 Sharpe/CAGR/MDD 幾乎是前視偏差的產物，不能作為任何策略有效性的證據。
2. **OOS 未被保護（selection on OOS）。** D1 的 exit5 / exit15 是看到 OOS 2022–2026「越短越好」後才補測的探索值；其 walk-forward 的 test 折（2023–2024、2025–2026）正是用來發現 exit5 的同一段 OOS，並非獨立 holdout。
3. **可重現性缺口。** `reports/agent_research/` 無 run.json、無參數/資料快照/程式版本；D1 exit5 的「成本 5/10 bps、leave-one-out」數字只在 FINDINGS 出現，無任何 CSV 或 script 產出。且資料 CSV 於 2026-11-18 被重新抓取，重跑數字已漂移（OOS Sharpe 1.9722 → 1.9801），無快照可復現。

### 逐項判定

| # | 實驗 | 原始判定 | Red Team 判定 | 主要理由 |
|---|---|---|---|---|
| 1 | B1 MA 慢線 | NO-GO | **REJECT** | 同意無平原；且受 lookahead 污染，Sharpe 數值不可信 |
| 2 | B2 TSMOM63=42 | NO-GO | **REJECT** | 同意 TX/TF 依賴、未達 +0.15 門檻；lookahead 下 +0.111 不成立 |
| 3 | A1 inverse-vol 60 | NEEDS-MORE | **REJECT** | +0.113 在 lookahead 誤差範圍內；拿掉 TF 即失效；不值得再測 |
| 4 | B6 現貨 confirmation | NO-GO | **REJECT** | 同意非單調、報酬下降；另有現貨資料 point-in-time 疑慮未解 |
| 5 | C2 ATR 停損 | NO-GO | **REJECT** | 同意 Sharpe/MDD 變差；停損效果在 lookahead 下更不可信 |
| 6 | D1 Donchian exit5 | CONDITIONAL | **REJECT** | 見下方專節 |
| 7 | E1 Carry/roll | NO-GO | **REJECT** | 同意無 alpha；term structure/roll 計算本身未驗證 |
| 8 | E2 CVaR overlay | NO-GO | **REJECT** | 同意成本後消失、LOO 不穩 |
| 9 | 2007–2014 危機壓力 | 壓力測試 | **REJECT（作為驗證證據）** | 同用 `ensemble_position`/`portfolio_returns`，lookahead 未修正；Sharpe 1.13 / 2008 +13.77% 同樣被高估，需修正後重跑 |

### D1 exit5 專節

- **exit5 是事後探索值**：預先註冊只有 10/20/30/40；5 與 15 是看到 OOS「越短越好」後補測，屬 selection bias。
- **PBO 0% / DSR≈1 偏樂觀且無效**：六個 exit 只在出場 lookback 不同、進場/vol/市場全同、彼此高度相關；CSCV/DSR 把高度相關配置當獨立 trial，PBO=0 只能證明「同一策略家族在 OOS 穩健」，不能證明「exit5 勝過 exit20」。更關鍵的是這些 PBO/DSR 都算在 lookahead 污染的報酬上。
- **實證反轉**：修正 lookahead 後 OOS Sharpe exit5=0.42 < exit20=0.45（exit10/15≈0.47 最佳）。原「越短越好、單調、exit5 最佳」的型態在修正後消失，exit5 反而劣於 baseline。
- **判定：REJECT**，不進正式版本候選。
- **是否做 pre-registered replication：否（現階段）。** exit5 的 edge 是 lookahead 假象，不應複製。應先修 lookahead（訊號 `shift(1)`）、採真實成本（fee_schedule + 換月/滑價）重跑全部；若之後某 exit 變化在「真正未見的 holdout（全新期間或第二市場）」仍存活，才考慮 pre-registered replication。

### 整體研究方向建議

1. **第一優先：修 1 日 lookahead**。`portfolio_returns`/`market_position` 對訊號 `shift(1)` 後才乘當日報酬，並讓 `trend_ensemble.py` 的 ensemble 與 component 路徑一致。
2. **修正後重跑 baseline + 全系列**，重建可信 Sharpe 基準（預期 OOS 會從 ~1.97 大幅下修至 ~0.5 以下）。
3. **補可重現性**：每實驗輸出 run.json（參數、資料 hash、程式版本），並在 reports 內保留資料快照，避免 CSV 覆寫漂移。
4. **OOS 紀律**：探索值不得再進入最終選參；walk-forward 的 test 折必須是從未用於任何選擇的期間。
5. 修正完成前，**任何實驗（含 baseline、crisis stress、DECISIONS 2026-11-18 的 1.4× 槓桿候選）都不得作為 paper/live 依據**——1.4× 候選的 Full Sharpe 2.129 / OOS 1.972 同樣建立在 lookahead 數字上，應一併凍結待重測。
