# LIVE 第一版發布紀錄 — 2026-12-31

> 用途：紀錄「自動化實盤（第一條線）」第一次進 LIVE 的完整狀態，供後續 session／換模型／稽核查閱。

## 一、發布摘要

| 項目 | 值 |
|---|---|
| 版本 | LIVE 第一版（v1） |
| 發布時間 | 2026-12-31 18:05（daemon 重啟進 LIVE） |
| 三道鎖 | ✅ 全開：`config.yaml` production=true＋simulation=false、`.env` ENABLE_LIVE_TRADING=true |
| 進 LIVE 標誌 | `logs/monitor.log` 出現「LIVE 模式：3 腿 broker 已建立（TXF Shioaji + TWN/MTWN SOR）」 |

## 二、本次組裝（E1–E5＋接線）

| 模組 | 檔案 | 角色 |
|---|---|---|
| 3 腿下單映射 | `broker/spread_orders.py` | evaluate → LegOrder/LegDepth |
| 3 腿執行器 | `execution/spread_executor.py` | SpreadExecutor（SpreadBroker3） |
| 模式 B 參數 | `monitor/manual_mode.py` | 自訂進場/平倉 Z |
| 平倉同步 | `monitor/position_sync.py` | 本地 vs 交易所比對 |
| 執行前 gate | `execution/gate.py` | KILL_SWITCH／保證金／口數 |
| live 下單入口 | `execution/live_order.py` | gate＋SpreadExecutor 封裝 |
| 3 腿 broker 建立 | `broker/live_brokers.py` | TXF Shioaji＋TWN/MTWN SOR |
| 組裝 | `monitor_spread.py` | 訊號層（books 回傳）＋下單層（LIVE 分支） |
| SOR 下單介面 | `broker/sor.py` | SorBroker（SOR prod/test 主機＋閘門） |

## 三、三腿遠價單測試＋清理（全通過）

| 腿 | 遠價單 | 結果 |
|---|---|---|
| TXFA7 買 1 @37788 | cd49fc3d | ✅ 掛出未成交 → 已取消 |
| TWN.2701 賣 1 @3400 | 012135 | ✅ 掛出未成交 → 「刪 1 口成功」 |
| MTWN.2701 賣 8 @3400 | 012158 | ✅ 掛出未成交 → 「刪 8 口成功」 |

- 遠價單用「遠離市價」驗證三腿下單鏈路，不成交、零風險。
- 測試踩坑詳見 [SOR_ORDER_OPERATIONS_GOTCHAS.md](../broker/SOR_ORDER_OPERATIONS_GOTCHAS.md)。

## 四、本次修復的 bug

| bug | 症狀 | 修復 |
|---|---|---|
| `check_execution` 回傳值 | `ValueError: not enough values to unpack (expected 3, got 2)` → step error | 解包 evaluate 結果再回傳（`ac5459d`） |
| Telegram 重複通知 | 每 5 分重複處理同一批 inbox（上百條） | `processed_any` 取代 `new_rows != rows`（`e10b12f`） |
| SOR 刪單 OrdID 順序 | send_order True 但 LeavesQty 不歸零 | 改 `F002000-{OrdNo}-{OrgSorRID}`（OrdNo 在前） |

## 五、看板與 Telegram 優化

- 看板文字中性化：紙上倉位→倉位、模擬訊號→訊號、PAPER→持倉期間（`46e54d8`）。
- 交易明細：只顯示最近 20 筆＋摺疊＋「完整對帳見價差日報」另開新頁（`ae41566`、`03878d5`）。
- Telegram 使用菜單：輸入 `?` 或無法辨識字元跳菜單；新增權益/保證金、系統/連線查詢（`7f452f2`）。

## 六、當前狀態（待命）

| 指標 | 值 |
|---|---|
| 持倉 | flat（無持倉） |
| 訊號 status | ready（流動性配對正常） |
| 進場門檻 | \|Z\| ≥ 2；出場回歸進場 Z−1.5 |
| 首筆範圍 | 1 TXF : 1 TWN + 8 MTWN |

- 進入 LIVE 後即為「待命」：僅當 `|Z| ≥ 2` 且流動性足夠時，才會自動下 3 腿單。

### Z 尺度切換說明（2026-12-31 觀察）

進 LIVE 重啟後，Z 一度從 +1.8 突變到 −0.24，**不是數據異常、也不是市場突變，是 baseline 切換**：

- 持倉（short）時，Z 用 **entry baseline**（12/21 進場固定，std=0.00365）。
- 平倉後（flat），Z 用 **load_baseline**（滾動，std=0.006706）。
- 兩者 std 差約 1.8 倍，因為 **12/18 後 spread 波動明顯變大**（10 日滾動 std 從 ~0.004 升到 ~0.007）。

影響：flat 狀態下進場門檻 `|Z|≥2` 需 spread 偏離 `2×0.006706 ≈ 0.0134`，比持倉時（std=0.00365）的門檻更寬——這是「反映近兩週價差波動變大」的合理行為，進場會更謹慎。

### 兩把尺：執行 Z vs 即時 Z（2026-12-31 看板新增對照）

看板 Z-score 圖新增一條「即時 Z」虛線，與「執行 Z」實線對照。**Z 不是絕對值，取決於用哪把尺**：

| 線 | 尺 | 回答的問題 |
|---|---|---|
| 執行 Z（實線） | 進場時 load_baseline、進場後**鎖 entry baseline** | 「相對我的進場，現在該不該出場」 |
| 即時 Z（虛線） | **始終 load_baseline 滾動**（日級 10 日、換月日排除、shift 1） | 「相對當前市場波動，價差偏離多大」 |

兩線關係：
- **空手（flat）**：重合（都用 load_baseline）。
- **持倉（short/long）**：背離，背離距離 = 「市場波動變大後，若仍用舊進場尺，會高估／低估多少偏離」。

參考價值：持倉期間兩線拉開的距離，是判斷「出場門檻該不該跟著市場走」的關鍵參考（例如 std 0.00365 → 0.006706 時，同樣的價差偏離，出場 Z 會被舊尺放大）。

> **後續定案（2026-12-31）**：經對比回測（`scripts/backtest_z_compare.py`），「鎖住 Z」在現行 entry=2.0 下累計少 2018 bp、持倉長 6.7 倍，故**出場改為「即時 Z」**（`executable.py` 不再用 entry.baseline 出場）。此後「執行 Z」與「即時 Z」在持倉期間也重合，本節「兩線背離」僅是定案前的歷史快照。詳見 [EXIT_Z_SCALE_DECISION_2026-12-31.md](EXIT_Z_SCALE_DECISION_2026-12-31.md)。

## 七、誠實標註（已知限制）

1. `execution_gate` 的 `margin_sufficient` 仍是佔位 `True`；實際保證金保護靠 ①`place_market_order` production fail-closed ②保證金子代理每 30 分雙邊檢核。第三層「執行前即時雙邊驗證」尚未接 `margin_status.txt`。
2. 3 腿「一起成交」的對帳（SpreadBroker3 難腿先送/補齊/回沖）僅在 mock 單元測試驗證，實盤端到端成交尚未發生（首筆實盤才會觸發）。
3. SOR 無測試環境帳戶（test 主機回 -20003），故三腿測試只能用 prod 遠價單（不成交）或最小口數實盤。
