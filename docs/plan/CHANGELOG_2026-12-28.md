# 2026-12-28 修正彙整（Changelog）

> 彙整今日（2026-12-28）的全部修正，含根因、動作、commit。

## 一、監控與告警

| 問題 | 根因 | 修正 | commit |
|---|---|---|---|
| 保證金檢核「未能完成」 | 週六休市期重啟 monitor → Shioaji 會話週一開盤後未回填書籍 → txf_mid=None → eval blocked → signal 無價 | 重啟 monitor 恢復；watchdog 告警從「3 白名單 reason」改成「非 market_closed 一律告警」 | `74cc83d` |

## 二、保證金雙腿分拆檢核

| 問題 | 修正 | commit |
|---|---|---|
| 用國內帳戶權益檢核「國內＋海期合併保證金」，mask 掉國外腿不足 | `margin_check.py --sor` 同時查 QBal（國內）＋QBalF（國外），compute 分腿（TXF 原始 70.1萬／MTWN×18 72.2萬），MDD 依名目比例分拆、總水位維持 196.9萬，任一腿 🔴 整體不足 | `5678e29` |

## 三、實單驗證 SOP

- 新增 `docs/plan/MTWN_LIVE_1LOT_VERIFICATION_SOP.md`：1 口 MTWN 買→平倉的九步流程、前置門檻（99QB 開通＋保證金＋盤中＋人在場）、風險上限（±2% ≈ ±NT$8,400）、完成判準。commit `9abd976`。

## 四、日報複核（unknown → pass）

| 問題 | 修正 | commit |
|---|---|---|
| 歷史報告的 z/spread 拿「今天的 signal」比對 → 永遠 unknown | `load_signal(date)` 讀 spread_monitor.csv 該日末筆；`recompute_z(asof_date)` 只算到當日 | `699f3e3` |
| z 對不上（差 1.2~2.7） | 根因＝監控用「進場錨定 entry.baseline」（std 0.00365），第二軌用「滾動 W10」（std 0.0057~0.0075） | z 改用 entry.baseline 重算 → 12/21-24 全數 pass（z delta ≤0.32） | `bcec32f` |

## 五、baseline look-ahead 修正＋回測重跑

| 問題 | 修正 | commit |
|---|---|---|
| live 的 `load_baseline()` 用 `iloc[-1]`（含當天收盤）＝look-ahead，z 被壓低 | 加回 `.shift(1)` 對齊回測（z 約 +0.25~0.28） | `4b3b7f7` |
| 回測基準過舊 | 重跑（entry 2.0）：全期 CAGR 8.64%／Sharpe 1.65／MDD -3.44%；OOS 15.1%／2.34／PF 3.80／bp 3208 | config 更新 | `aa6ac09` |

## 六、仍掛待辦

1. **持倉 z 語意統一**（回測「滾動 z」vs live「錨定 entry.baseline」）——待目前做空出場後再動交易核心。
2. **99QB 交易額度**——等營業員開通；之後重測看 8042 簽章是否已過。
3. **海期帳戶國外腿**：QBalF 60萬 < 原始 72.2萬，需再入金（或券商調額度）才能開海期腿倉。
