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

---

## 2026-11-23 19:00 獨立 Red Team 審查（freeze gate）

> 審查者：Red Team Reviewer（獨立）
> 範圍：B1/B2/A1/B6/C2/D1/E1/E2 + 2007–2014 危機壓力 + 補遺 G1/basis-phantom/G2/日內/FVG/friction/G3
> 方法：逐檔比對 FINDINGS / DECISIONS / KNOWLEDGE_GRAPH / BACKLOG / RED_TEAM_BRIEF，核查
>       `reports/agent_research/*/metrics.csv`、`scripts/*.py`、`src/tw_futures/research/trend.py`，
>       確認 lookahead 修正狀態與可重現性產物。

### 全域確認（先於逐項）

1. **lookahead 修正已落地於核心路徑**：`src/tw_futures/research/trend.py` 的
   `donchian_positions`（rolling 窗 `.shift(1)` + 尾端 `.shift(1)`）、`tsmom_positions`、
   `ma_positions` 皆對訊號 `shift(1)`；`portfolio_returns` 以 `pos[t]·ret[t]` 結算且 `pos[t]`
   只含 ≤t−1 資訊 → 無前視。`trend_ensemble.py`、`stress_2007_2015.py` 皆委派此模組。
   （Donchian 雙 shift 屬定義性保守一日，非 bug，同 LOOKAHEAD_BUG.md §6。）
2. **D1 PBO/DSR 產物是 stale（pre-fix）**：`reports/agent_research/2026-11-16_D1_pbo/`
   （metrics/walkforward/summary）時間戳 2026-11-16 13:38，早於 11-18 修正；exit5 full Sharpe 2.417、
   WF OOS 2.50、PBO 0%、DSR≈1 全建立在 lookahead 污染報酬上。修正後的 `2026-11-16_D1/metrics.csv`
   （11-18 20:55）僅含 10/20/30/40，**無 exit5/15 重跑**。
3. **可重現性＝0**：`reports/` 全樹 `run.json` 數量 0；G3（+50%/+44.6%）僅存在 FINDINGS 文字，
   無 script、無 metrics/returns/trades、無資料快照（git commit `bf3a35d`/`1e2f07a` 只改 FINDINGS.md）。
4. **OOS 跨實驗重複使用（selection on OOS）**：B1/B2/A1/B6/C2/D1/E1/E2 + 1.4× 候選共用同一
   OOS 窗口 2022–2026 做「只跑一次」的評估；單一實驗內 OOS 未重複，但「實驗序列」對同一 OOS
   反覆 peek，D1 exit5 的 WF test 折（2023–24、2025–26）正是用來發現 exit5 的同一段 → circular。
5. **危機壓力報告是 pre-fix**：`CRISIS_STRESS_2007_2015.md`（Sharpe 1.13 / 2008 +13.77%）為修正前
   數字；`reports/crisis_stress/yearly.csv`（2008 0.1377）同為 stale，尚未以修正後 pipeline 重跑。

### 逐項判定

| # | 實驗 | Red Team 判定 | 主要理由 |
|---|---|---|---|
| 1 | B1 MA 慢線 | REJECT | 修正後無平原；原 +0.034 不成立 |
| 2 | B2 TSMOM63=42 | REJECT | TX/TF 依賴、未達 +0.15；修正後 OOS 0.375 劣於 baseline 0.480 |
| 3 | A1 inverse-vol 60 | REJECT | +0.113 在 lookahead 誤差內；拿掉 TF 即失效；不值得再測 |
| 4 | B6 現貨 confirmation | REJECT | threshold 非單調；binary 0.2 成本 10bps Sharpe 0.164 崩潰；point-in-time 未解 |
| 5 | C2 ATR 停損 | REJECT | 修正後 MDD −12.7~−15.2% 違反 10% 上限；停損同日歸零有前視殘留 |
| 6 | D1 Donchian exit5 | REJECT | 見專節 |
| 7 | E1 Carry/roll | REJECT | 無 alpha；term structure/roll 計算本身未驗證 |
| 8 | E2 CVaR overlay | REJECT | 成本後優勢消失、LOO 不穩；修正後 0.553 未補完成本/LOO |
| 9 | 2007–2014 危機壓力 | REJECT（作為證據） | pre-fix Sharpe 1.13 高估，需修正後重跑 |
| 10 | G1 期現基差套利 | REJECT（+方法學無效） | 15 分 phantom；同步 1分K basis 太薄 edge 消失 |
| 11 | basis phantom 驗證 | REJECT（策略）／PASS（方法學更正） | 確認 edge=phantom；更正本身正確 |
| 12 | G2 配對交易 | REJECT | 協整不穩；beta 前視修正後賠錢（MDD 近 −100%） |
| 13 | 日內 Donchian/雙均線/回踩 | REJECT | 多次前視（t4.31→0.79、Sharpe9.06→1.08） |
| 14 | FVG 缺口回補 | REJECT | 2 贏家 6 輸家；成本 0.1% 誤植（→0.42%）；過擬合 |
| 15 | 摩擦成本更正 | PASS（結論級更正） | 個股期貨 0.42% vs 台指 0.015%（~30×）；影響所有個股期貨回測，採納 |
| 16 | G3 價差套利（EWT/FLTW） | CONDITIONAL（上限 NEEDS-MORE）；+50% 作為證據=REJECT | 見專節 |

### D1 exit5 專節（重點）

1. **exit5 是事後探索值**：預先註冊 10/20/30/40；5/15 為 OOS「越短越好」後補測 = selection bias。
2. **PBO 0% / DSR≈1 兩層失效**：(a) 產物 stale，建立在 lookahead 污染報酬（exit5 full Sharpe 2.417）；
   (b) 六 exit 僅出場 lookback 不同，進場/vol/市場全同、高度相關，CSCV/DSR 把相關配置當獨立 trial，
   PBO=0 只能證明「同一策略家族 OOS 穩健」，不能證明 exit5 勝過 exit20。
3. **修正後實證反轉**：exit5 OOS Sharpe 0.457 < exit20 0.480（exit10/15≈0.47 最佳），
   「越短越好、單調、exit5 最佳」型態在修正後消失。
4. **判定 REJECT**，不進正式版本候選。
5. **pre-registered replication：否（現階段）**。exit5 的 edge 是 lookahead 假象，不應複製。

### G3 專節

- 探索值（+50.2%/+44.6%）**不可作為 edge 證據**：無 script/run.json/資料快照（不可重現）、
  EWT/FLTW 為美國 ETF proxy（溢折價/追蹤誤差）、含未避險 USD 曝險（自述匯率佔 30%）、
  成本 0.03% 對跨市場（含 leg risk／夜盤流動性／FX spread）過度樂觀。
- 但「價差 > 摩擦」的方向邏輯成立（2% 價差 vs 台指 0.015% 摩擦 ≈133×），屬合法假設生成。
- **判定 CONDITIONAL（上限 NEEDS-MORE）**：freeze gate 只能釋放到「正式 G3 pre-registered 實驗」
  （`PROPOSAL_G3_SPREAD_ARB.md`），以真實 TWN 期貨 + 匯率避險對照 + 0.03/0.05/0.10 成本敏感度 +
  run.json/資料快照執行；+50% 數字一律下修到「假設」。
- 若真實期貨版背離、或 0.05% 成本後消失 → REJECT（ETF artifact）。

### 整體研究方向建議

1. 把 run.json + 資料快照列為**硬 gate**（不只 G3）；現況全樹 0 run.json 是系統性缺口。
2. G3 是唯一存活正向線索，但僅為假設；先解真實 TWN 期貨資料 blocker，否則此方向判定上限 NEEDS-MORE。
3. 方向性（技術進場）已反覆證偽（四次前視 + 修正後 edge≈0/<摩擦），維持封存是正確決策。
4. 建議 Lead 進一步驗證：(a) paper_daily 訊號是否已停用被否定的趨勢 ensemble（DECISIONS 11-19 已標記）；
   (b) 危機壓力以修正後 pipeline 重跑，重建 2007–2014 真實 Sharpe。

### 結論

- 原始 8 實驗 + 危機壓力：全數 REJECT（作為正式版本候選），與 11-18 prior review 一致並獨立確認。
- 補遺 7 實驗：G1/G2/日內/FVG = REJECT；friction 更正 = PASS；G3 = CONDITIONAL（僅放行正式實驗）。
- 無任何實驗達 IMPROVEMENT；不批准任何 config/src/live 變更。
