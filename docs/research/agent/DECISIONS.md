> ⚠️ **本文件含 2026-11-18 以前的績效數字，已因全域 1 日 lookahead 失效。**
> 修正後結果見 [LOOKAHEAD_BUG.md](LOOKAHEAD_BUG.md) 與 [CORRECTED_EXPERIMENTS.md](CORRECTED_EXPERIMENTS.md)。

# Research Decisions

## 2026-11-16

### 建立 Research OS
- 採用 stage-gated loop
- 角色：Director / Executor / Reviewer / Curator
- 正式版本仍由 Lead 批准
- 每週最多 1 個主要實驗

### 初始優先序
1. B1+B2 lookback 平原
2. A1 權重法
3. C2 ATR 停損

### 2026-11-16 B1/B2
- B1 MA slow 60→80/100/120：NO-GO
  - MA80 OOS Sharpe 2.007 vs 1.972，未達 +0.15
  - MA100/120 無平原
- B2 TSMOM63 42：NEEDS-MORE
  - OOS 2.083 vs 1.972（+0.111）
  - MDD -6.16% vs -6.60%
  - 尚未 robustness / leave-one-market-out / 10 bps
- B2 TSMOM126 105/147：NO-GO
- 下一輪：B2=42 robustness，或 A1

### 2026-11-16 B2=42 robustness
- NO-GO
- 成本 10 bps 仍略勝 baseline 同成本（1.917 vs 1.824）
- 但未達 +0.15 門檻
- leave-one-out 移除 TX/TF 後低於 baseline
- 依賴 TX/TF，不進正式版本
- 下一輪：A1 權重法或 B6 現貨 confirmation

### 2026-11-16 A1 權重
- inverse-vol 60 OOS 2.085 vs 1.972（+0.113）
- MDD -6.36% vs -6.60%
- 未達 +0.15；leave-one-out 拿掉 TF 後 1.903
- 判定 NEEDS-MORE，不進正式版本
- 下一輪：B6 現貨 confirmation 或 C2 ATR 停損

### 2026-11-16 B6 現貨 confirmation
- NO-GO
- baseline OOS 1.972 / MDD -6.60%
- 部分 threshold 降 MDD 到 -4.2%，但報酬下降
- threshold 非單調，無穩定平原
- 現貨 flow 僅 33 龍頭/265 as-of，非全市場
- 不進正式版本；僅保留 risk overlay 觀察
- 下一輪：C2 ATR 停損或補 agent

### 2026-11-16 C2 ATR stop
- NO-GO
- baseline OOS Sharpe 1.972 / MDD -6.60%
- ATR2 1.912 / -8.27%; ATR3 1.832 / -8.33%; ATR4 1.837 / -8.33%
- 停損讓報酬上升但風險調整變差
- 不進正式版本

### 2026-11-16 D1 Donchian exit
- 預先註冊 exit10 OOS 2.115（+0.143），未達 +0.15
- 探索 exit5 OOS 2.241（+0.269）、MDD -5.94%
- exit5 成本 10 bps 2.081；leave-one-out 全部 > baseline
- 但 exit5 非預先註冊、單調無平原、未 PBO/獨立 review
- 判定 NEEDS-MORE，不進正式版本
- 下一輪：exit5 PBO/DSR + Red Team

### 2026-11-16 D1 exit5 PBO/DSR
- PBO 0.0%；四折都選 exit5
- OOS Sharpe 2.50、MDD -5.94%、DSR≈1
- 但 exit5 是事後探索值
- 判定 CONDITIONAL，不進正式版本
- 需獨立 Red Team + pre-registered replication

### 2026-11-17 HFT / 造市定位
- 個人交易者，非機構
- HFT / market making 只保留架構與知識圖譜
- 不進 backlog、不進 paper/live
- 原因：colocation、FPGA、L2/L3、造市資格、硬體維運成本
- 見 ADR 0002
- 低頻研究方向：carry/roll、CVaR、relative value、regime

### 2026-11-17 Carry / roll yield
- NO-GO
- baseline OOS 1.972
- carry standalone OOS -0.107 ~ 0.126，MDD -12.5% ~ -17.7%
- 50/50 blend OOS 0.974
- carry filter OOS 1.757、MDD -5.60%
- 只降 MDD，Sharpe 不足，不進正式版本
- 不再調 threshold；若要重做，先改 term structure / roll 計算

### 2026-11-17 CVaR / tail-risk sizing
- NO-GO
- baseline OOS 1.972 / MDD -6.60%
- 最佳候選 window120/1%：OOS 1.978 / MDD -5.57%
- 成本 10 bps 後 Sharpe 1.830，幾乎等於 baseline
- leave-one-out 拿掉 TX/TF/XIF 都低於 baseline
- 只換到小幅 MDD，不進正式版本
- 不再調 window/target

### 2026-11-18 候選版本：槓桿 1.4×
- 狀態 CANDIDATE，非正式
- Full CAGR 25.29%、Sharpe 2.129、MDD -9.14%
- OOS CAGR 23.22%、Sharpe 1.972、MDD -9.14%
- 10 bps 下 MDD -9.6%，接近上限
- 未改正式 config；採納需 Red Team + 風險上限調整 + 人類批准

### 2026-11-18 全域 lookahead 修正（CRITICAL）
- 發現 1 日前視偏差污染所有實驗與 baseline
- 修正後 baseline：Full Sharpe 0.776 / OOS 0.480 / MDD -11.56%
- 先前 Sharpe 2.13/1.97 與所有改善結論失效
- D1 exit5 REJECT；1.4× 候選 INVALIDATED
- 重跑全部前，不採納任何策略、不放 paper、不談 live

### 2026-11-18 修正後重跑全部實驗
- baseline OOS 0.480 / MDD -9.83%
- B1/B2/A1/C2/D1/E1 皆 NO-GO（無大而穩健改善）
- B6 binary 0.2：OOS 0.832 / MDD -5.87%，NEEDS-MORE（threshold 事後 + exposure 未查）
- E2 cvar120/1%：OOS 0.553 / MDD -7.76%，NEEDS-MORE（需成本/LOO）
- C2 停損：Sharpe 略升但 MDD -12.7% 以上，NO-GO
- 結論：trend ensemble edge 弱；不採納任何變體/槓桿

### 2026-11-18 B6 binary 深入查證
- binary 0.2：avg gross 0.155、flat 66%、trades 382
- 成本 2/5/10 bps：Sharpe 0.832 / 0.582 / 0.164
- threshold 0.3 Sharpe 1.024，無高原、事後選值
- 判定 NO-GO：低 exposure + 高週轉，成本後崩潰

### 2026-11-18 S1 波動壓縮突破
- NO-GO
- squeeze TX OOS Sharpe 0.067 / MDD -20.25%
- squeeze 4 OOS Sharpe -0.023 / MDD -11.25%
- 過度限制進場、錯過趨勢，不調參硬拗

### 2026-11-18 S2 均值回歸
- NO-GO
- meanrev TX OOS Sharpe 0.061 / MDD -21.37%；Full Sharpe -0.073
- 單邊趨勢中逆勢虧損，停損無效

### 2026-11-18 H1 / H1.1 VCP 選股
- H1 NO-GO：OOS Sharpe 0.796 / MDD -42.29%
- H1.1 regime：OOS Sharpe 0.957 / MDD -42.29%，NEEDS-MORE
- Sharpe 未顯著勝 TAIEX；MDD 過深
- 下一步：加 per-position 停損 5–8%

### 2026-11-18 H2a / H2b VCP
- H2a NEEDS-MORE：OOS Sharpe 0.732 / MDD -18.18%（MDD 優於 TAIEX，但 Sharpe 低）
- H2b NO-GO：-7% stop 使 Sharpe 0.539 / MDD -22.84%
- 修正後，無策略在風險調整上勝過 TAIEX

### 2026-11-18 VCP 篩選研究
- NO-GO：日線 VCP 型態後續漲幅與隨機無差異
- 參數掃描無法提高交集
- 台灣日線複製 VCP 無 edge

### 2026-11-18 VCP 篩選（嚴格版）
- 寬鬆版無 edge（4554 setups，命中≈50%）
- 嚴格版（突破量>1.5×50日均量）：351 setups，20/40 日 OOS mean 2.1%–6.8%、hit 53%–62%
- 右偏、樣本小，需轉可交易回測（成本/倉位/停損）再確認

### 2026-11-18 VCP 可交易回測
- 現股成本下無 edge；個股期貨 OOS Sharpe 1.25 勝 TAIEX，但 Full MDD -48% 以上
- 不進 live；edge 不穩定、regime 依賴

### 2026-11-18 VCP Trade-level R:R
- 第一個正期望值：勝率 40%、PF 1.8–2.4、mean +0.4～+0.75R
- 右偏（median 負）、需 IS/OOS + 年化 + 倉位模擬

### 2026-11-18 VCP 出場研究
- ATR4 為實用平衡點：組合 CAGR 7.35%、Sharpe 0.82、MDD -9.86%
- MA10/MA20 出場較差；放寬 ATR 提升 PF 但組合 CAGR 高原在 ~7.3%


### 2026-11-18 最終結論（日線研究階段結束）
- 全域 lookahead 已修正，先前 Sharpe 2.13/1.97 全數作廢
- 修正後真實基準：趨勢 Sharpe 0.48；VCP trade-level PF 2.4（但年化 ~7%）
- 小型個股期貨版 21% 年化 = 選樣偏差（用 2021+ 掛牌合約回測 2018 妖股），point-in-time 修正後 ≈ 0%
- 結論：日線 + 台灣市場，無「可交易」的穩健 alpha
- 系統定位：低成本 beta + 風控 + 自動化

### 後續（改日繼續）
- VCP 選股策略保留，待台灣小型個股期貨有更長歷史、或換日內頻率後再驗證

### 2026-11-19 G1 期現基差套利
- NO-GO：毛 PF 87 但現貨 ETF 成本後 PF 0.96
- 台灣期現基差太薄，成本吃掉收斂
- 下一步：G2 配對/統計套利（期貨對期貨，低成本）

### 2026-11-19 G1 方法學修正
- 日線回測期現套利 = Phantom Alpha（13:30/13:45 錯位 + 無 Bid/Ask）
- G1 改判：無法用日線評估，需 1 分鐘/tick + 五檔報價 + point-in-time
- 資料源：Shioaji（歷史 tick/1分K + 五檔）——但卡正式權限

### 2026-11-19 目標設定與後續
- 目標 18% 整戶年化：需「部署≈100% × 每筆 1.39%/月」或「部署 86% × 每筆 1.61%」
- 現實（部署 86% × 每筆 1.0%）= 約 10.8%/年
- 待 tick/1分K：分析個股結算前 1 個月正價差的分布（常態水準）

### 2026-11-19 basis 回歸風控結論
- 不用 basis 停損（會洗單+擋不住跳空），改用「部位名目 ≤ 帳戶 8%」
- 台積電：標準期貨需 6000萬、小型期貨需 300萬；360萬只能做小型

### 2026-11-19 basis 集中部位結論
- 部位 20~25% + 3 檔並行（Sharpe 1.63）優於極度集中（K=1~2）
- 8%/12% 過保守；報酬需 X≥20%
- 數字為日線 phantom，tick 版待校正

### 2026-11-19 Phase 1 同步 basis 結論
- 日線 basis 波動放大 12~16 倍（15分鐘錯位）
- 同步 basis 太薄（台積電 0 天超過成本門檻），basis 回歸 edge 不成立
- 後續：全量回補 2022~2026 再確認，但方向已明確（phantom 為主因）

### 2026-11-19 配對交易（G2）結論
- 固定 beta：Sharpe 0.3~0.5（弱）；滾動 beta：賠錢（MDD 近 -100%）
- 台灣個股期貨協整關係不穩定，配對交易無 edge
- NO-GO

### 2026-11-19 日內 Donchian 突破結論
- TXF 5分K 三組參數，毛績效 Sharpe ~0，滑價後更糟
- 台指期日內趨勢突破無 edge
- NO-GO

### 2026-11-19 雙均線方向結論
- 「20MA+5MA 同向」預測當天：t 4.31（前視）→ 0.79（修正後）
- 用當日收盤分類當日 = 循環論證，修正後無 edge
- NO-GO

### 2026-11-19 法人先行假設結論
- 全 universe 特徵工程：法人增減持 vs 漲跌，同期 +0.45、領先 +0.02
- 法人是「追價」不是「先行」；融資與股價無關
- 法人連買本質 = 短期動量確認，非先知資訊
- NO-GO（作為「先行訊號」）

### 2026-11-19 回踩短線結論
- 原「五道關卡全過」= 前視（用完整時段找最低點）
- 修正後 Sharpe 9.06 → 1.08，無 edge
- NO-GO（第四個 look-ahead 教訓）

### 2026-11-19 前視 gate 建立
- 建立 lookahead_gate.py：靜態 lint + 因果 harness + CLI + 7 項清單
- 制度化防線：任何回測接受前先過 gate
- 核心認知：OOS 切分抓不到「訊號構造」裡的前視

### 2026-11-19 VCP 策略（唯一存活）優化
- 唯一通過前視 gate + 11 年 IS/OOS 的策略
- 優化：bk 1.5→1.2（交易數 1.75 倍）、時間出場（勝過 ATR）、持有180天、緊停損-5%
- 最終：全期 CAGR 17.9%（IS 真實 10.5%）、Sharpe 0.93、MDD -21.6%
- 結構：77.8% 停損 -5% + 22.2% 贏家 +69%

### 2026-11-19 2019 虧損歸因
- 2019 牛市卻 -14.2%：主因 2019/5 華為禁令 + 鋸齒市被緊停損反覆洗出
- VCP 弱點是「鋸齒/洗盤市」，不是單純熊市
- 待驗證：趨勢品質/波動率過濾、放空版 VCP、大盤擇時

### 2026-11-19 架構檢討（重要）
- ⚠️ 每日 Paper Signal 仍用「趨勢 ensemble」（Sharpe 0.48 已否定）→ 需檢討
- ⚠️ 策略註冊表 7 檔未標 NO-GO 狀態
- ❌ VCP 未整合進 src/strategy（只在 scripts/）
- 下一步：paper 訊號與註冊表對齊最新結論

### 2026-11-19 G2 配對交易結論
- 固定 beta Sharpe 0.3~0.5（弱）；滾動 beta 賠錢（MDD 近 -100%）
- 台灣個股期貨協整關係不穩定，配對交易無 edge → NO-GO

### 2026-11-19 日內方向性結論
- TXF 5分K Donchian、雙均線（t=4.31 前視→0.79）、回踩短線（Sharpe 9.06→1.08 前視）全數 NO-GO
- 累計四次前視教訓 → 建立 lookahead_gate.py 制度化防線
- 方向性交易（進場訊號）在台股無可交易 edge

### 2026-11-20 FVG 缺口回補結論
- 廣達單標的看似 +20%，跨 5 檔電子股 -33.4%（PF 0.90）→ 過擬合
- 20/30 分低價股 8 檔「收盤平倉 +2.6%」唯一正，但 2 贏家 6 輸家、MDD -44% → 不可交易
- NO-GO；核心規律：淺回補>深回補、不設停損>設停損

### 2026-11-20 方向轉向（策略級決策）
- 「公開技術進場訊號已被套利掉、短線均值回歸 edge < 摩擦成本」→ 方向性交易封存
- 轉向「價差/套利」（相對價值），呼應用戶「台指價差 10 年 10 倍」情報

### 2026-11-22 摩擦成本更正（結論級）
- 個股期貨來回成本 0.1% 誤植 → 正確 0.22%（限價進+市價出）~0.42%（市價雙邊）
- 台指期貨 ~0.015%；個股期貨摩擦是台指的 ~30 倍
- 影響：FVG「+2.6%」用正確成本會變負；期現打平價差 0.7%→約 1.0%

### 2026-11-22 G3 台指 vs 摩台指價差套利（探索，未判定）
- EWT proxy：139 次、年化 +50.2%、MDD -8.7%、Sharpe 3.09、每年皆正
- FLTW 交叉驗證：年化 +44.6%、Sharpe 2.78、PnL 相關 0.723
- 結論：價差回歸「方向真實」，但「+50% 年化」精確值需真實 TWN 期貨確認
- **未判定、無獨立 review、無 run.json** → 依 gate 不得作為證據，pending Red Team

### 2026-11-23 freeze 週會（未開實驗）
- freeze gate 鎖定中（19:00 前）；最新 experiment（G3 探索）無 Red Team review
- 本週只做：補 G3 proposal、同步 BACKLOG/DECISIONS/KNOWLEDGE_GRAPH、更新 Red Team brief
- 下一步：19:00 Red Team 完成後，依判定決定 G3 是否開正式實驗

### 2026-11-26 paper 出場覆蓋層（實作 + 驗證）
- 新增 `src/tw_futures/paper_exit.py`、`scripts/backtest_paper_exit.py`；`paper_daily.py` 接入、config 開關控制
- 驗證設定：IS = TX_rolladj 2015-2023（615 筆）、OOS = TMF_rolladj 2024-07~2026-11（105 筆）；成本 50/邊 + 稅 0.00002 + 1 tick 滑價/邊
- **2×ATR 硬停損**：IS +44.2% / OOS +10.9%（baseline +43.8% / +10.0%），stop 1.5/2.0/2.5 無懸崖 → **已啟用**
- **ATR 移動停利**（MFE 回吐 1×ATR）：IS Sharpe 0.553→0.287、MDD -16.6%→-25.2%；trail_atr 1.25 即崩到 0.215 → 不啟用
- **保本停損**（MFE≥1×ATR 回到成本價出）：IS +35.2%、全期累積較 baseline 少約 8pp；OOS 僅 +0.9pp → 不啟用
- **誤差平倉**（<0.5 口且扣成本有利）：回測從未觸發；實際誤差來自 0.94 口取整，此規則解不到
- config 最終：`exit.enabled=true`、`stop_enabled=true`、`trail_enabled=false`、`breakeven_enabled=false`、`stop_atr=2.0`
- 誤差問題真正解法：提高 `capital_twd`（2 口以上）或改小數名目，不靠出場規則
- 詳見 `docs/research/PAPER_EXIT_OVERLAY.md`、`docs/superpowers/specs/2026-11-26-paper-exit-overlay-design.md`
