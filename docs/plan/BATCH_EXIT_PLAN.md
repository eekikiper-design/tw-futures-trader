# MTWN 平倉深度不足：現況與「分批出場」方案

> 建立：2026-12-24 ｜ 現況觸發：持倉做空（2026-12-21 進場 Z=2.0068），Z 已 3.8 且平倉腿被深度擋下
> 方向：**平倉深度不足時，以「分批出場」為主方案**（使用者 2026-12-24 定案）

## 一、現況

`execution_check` 現在是 `ready`，但帶 `held_exit_depth_insufficient`：

| 檢查（`executable.py` 第 182 行） | 要求 | 現況 |
|---|---|---|
| 平倉腿 TXF 深度 | ≥ QTY["TXF"]=1 | 通常夠 |
| 平倉腿 TWN 深度 | ≥ QTY["TWN"]=1 | 通常夠 |
| **平倉腿 MTWN 深度** | **≥ QTY["MTWN"]=8** | **常不足（微型契約買方掛單薄）** |

- 平倉（做空 = 買回）要一次吃滿「1 TXF : 1 TWN + 8 MTWN」的深度，任一腿不足 → 整筆平倉 blocked（`held_exit_depth_insufficient`）。
- 影響：即使 Z 回到平倉門檻（進場 Z−1.5 ≈ 0.5）或觸發 -3% 停損，**平倉訊號照發、執行卻被深度擋下**，持倉與風險繼續累積（今日 Z 已到 3.804，浮動偏逆擴大）。

## 二、分批出場方案（主採）

**原則**：平倉不再要求「一次吃滿 QTY」，改為**多輪分批**，每輪只吃「當時盤面給得起的深度」，直到 flat。

### 2.1 分批規則（草案）

1. **每輪量**：各腿取 `min(可用深度, 剩餘部位)`——
   - MTWN：8 口可拆成例如 4+4 或依買方掛單量逐輪吃（每輪 ≥1 口）；
   - TWN、TXF：各 1 口（最小契約不可再拆），在**對應 MTWN 比例湊齊的輪次**一起出（維持價差避險比例 1 TXF : 18 微等效）。
2. **觸發條件**：與現行一致——即時 Z 回到平倉門檻（進場 Z±1.5）或 -3% 停損；每輪各自依當下的 Z/價差判斷。
3. **輪次間隔**：每分鐘監控循環評估一次；本輪深度不足就等下一輪（不硬塞市價）。
4. **停損優先**：-3% 停損觸發時，分批照跑但**優先於一切**（能出多少先出多少，不因湊不齊比例而全不出）。

### 2.2 資料/狀態配套

- `position.json` 增加「剩餘部位」（`remaining_txf/twn/mtwn`），分批後遞減；歸零 → `state=flat`。
- 平倉記錄（**2026-12-24 定案：整批一筆＋明細檔**）：
  - `paper_trades.csv`：**整個部位平完才 append 一筆**（與現行單筆平倉同格式），`exit_ts`=最後一輪時間、`exit_*`=最後一輪價、`pnl`=整批加總、`reason` 標 `batched_exit(共n輪)`。
  - 明細檔 `reports/paper/paper_exit_batches.csv`：**每輪一筆**，欄位 `entry_ts, round, ts, txf, txf_qty, twn, twn_qty, mtwn, mtwn_qty, spread, z, pnl, cum_pnl`（供複核/日報對帳各輪足跡）。
- 健康檢查（watchdog）：分批平倉進行中不視為故障；但「平倉訊號已發出卻連續 N 分鐘完全沒出到」要告警（新增 `exit_stalled`）。

## 三、實作步驟

1. ✅ `executable.py` 的 `evaluate()`：平倉側改「分批」——本輪可平量 = `min(盤面深度, 剩餘部位)`；停損輪次至少出 1；三腿全 0 才 blocked（2026-12-24 完成）。
2. ✅ `monitor_spread.py`：分批狀態機（每輪平 `exec_qty` → 更新 `position.json` 剩餘 → 最後一輪 flat）；停損優先。
3. ✅ `position.json` 結構：`remaining`＋`rounds_done`；平倉記錄＝整批一筆（`paper_trades.csv`）＋明細檔（`paper_exit_batches.csv`，含每輪 pnl/cum_pnl）。
4. ✅ 測試：`tests/test_executable_spread.py` 新增「深度不足 → 分批平倉」（`test_held_exit_batches_by_available_depth`）＋「停損輪次至少出 1」（`test_stop_exit_forces_at_least_one_per_leg`）；相關 21 tests 通過。
5. ⬜ 上線前：紅隊複核分批邏輯（部分成交的帳務一致性、重啟後剩餘部位還原）。

## 四、注意事項

- **LIVE 的保證金口數是動態的**（依保證金水位），分批的「每輪量」在 PAPER 用 QTY 模擬；LIVE 實作時每輪量要對應實際下單口數。
- 分批會增加成交次數與滑價/手續費，觸發條件（Z±1.5、-3%）與輪次間隔要在回測裡重驗（現行回測假設一輪平完）。
- AI 仍只讀＋報告＋PR，不下單；分批平倉的 PAPER 先行驗證，LIVE 需人核准。
