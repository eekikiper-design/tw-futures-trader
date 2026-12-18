# 策略狀態總表（對齊最新研究結論）

> 2026-11-19 檢討。把「每日 Paper / 風控 / 策略註冊表」對齊今天的研究結論。
> **2026-12-18 補記**：下表屬 TMF／個股期貨研究歷史，不是現行價差訊號清單。TXF × MTWN PAPER 政策與 TXF × TWN 參考價的分工見[選約紀錄](../architecture/SPREAD_CONTRACT_POLICY_2026-12-18.md)；純微與大＋微尚未用同步多檔行情驗證，見[實盤前計畫](../plan/SPREAD_LIVE_READINESS_2026-12-18.md)。

## 1. 每日 Paper Signal（paper_daily.py）

| 項目 | 現況 | 狀態 |
|---|---|---|
| 標的 | TMF 微型臺指（200萬） | — |
| 訊號 | 趨勢 ensemble：Donchian(55,20) + TSMOM(63/126) + MA(20,60) | ⚠️ 待檢討 |
| 定位 | DECISIONS 已寫「低成本 beta + 風控 + 自動化」 | — |

```text
⚠️ 問題：趨勢 ensemble 的成分（Donchian、MA）正是今天被否定「無 edge」的訊號。
   系統本身定位是「beta 不是 alpha」，所以不算錯誤，
   但「Donchian 突破 / MA 交叉」在台指期已被驗證無 edge，
   這些成分對「beta 捕捉」的貢獻存疑。
→ 待辦：檢討 paper 訊號是否改用更簡單的「純 beta」或「擇時 beta」
```

## 2. 策略註冊表（src/tw_futures/strategy/）

| 策略 | 今天研究關聯 | 狀態 |
|---|---|---|
| opening_range_breakout | 日內 Donchian/ORB 無 edge | ⚠️ 相關，需複查 |
| ma_cross | 雙均線/MA 訊號 look-ahead | ⚠️ 相關，需複查 |
| mean_reversion | basis 回歸 phantom | ⚠️ 相關，需複查 |
| pbd | （未測） | 未驗證 |
| market_profile_80 | （未測） | 未驗證 |
| range_reversal | （未測） | 未驗證 |
| rsi_kd_macd | （未測） | 未驗證 |

```text
⚠️ 註冊表策略「沒有標記 NO-GO / 未驗證」狀態。
   今天的否定結論（Donchian/MA/回歸）與這些策略「相關但非同一策略」，
   不應直接下架，但應標記「需複查」並補上狀態欄位。
→ 待辦：註冊表加「status」欄位（verified / unverified / no-go）
```

## 3. VCP（唯一通過驗證的策略）

| 項目 | 現況 | 狀態 |
|---|---|---|
| 位置 | 只在 scripts/vcp_*.py | ❌ 未整合 |
| 狀態 | 前視 gate 通過 + 11 年 IS/OOS | ✅ verified |

```text
❌ VCP 是今天唯一「通過前視 gate + 11 年 IS/OOS」的策略，
   但還沒整合進 src/tw_futures/strategy/，也還沒進 paper 系統。
→ 待辦：把 VCP 整合成正式 Strategy，並標記為「verified」
```

## 4. 前視 Gate

| 項目 | 狀態 |
|---|---|
| src/tw_futures/lookahead_gate.py + CLI | ✅ 已建立 |
| 測試 | ✅ 7+ 筆測試 |

## 進版清單（待辦）

- [ ] Paper Signal 檢討：趨勢 ensemble → 純 beta / 擇時 beta？
- [ ] 策略註冊表加 status 欄位（verified/unverified/no-go）
- [ ] VCP 整合進 src/strategy/（標 verified）
- [ ] 前視 gate 接到 backtest/paper/live 流程（目前只有 CLI 手動跑）
