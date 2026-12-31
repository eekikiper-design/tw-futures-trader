# 價差 L1 引擎整合——設計與里程碑

> 建立：2026-12-31 ｜ 目的：把「價差訊號 + 3 腿下單 + 對帳 + 風控」接成可 24/7 自動交易的 L1 引擎，填補「進入實盤」的最後缺口。

## 一、現狀與缺口

| 已就緒 | 元件 | 狀態 |
|---|---|---|
| 價差訊號 | `monitor/executable.py:evaluate`（Z 進出場＋分批平倉＋深度檢查） | ✅ PAPER 用 |
| 3 腿下單 | `broker/spread_broker3.py:SpreadBroker3`（難腿先、補齊、回沖） | ✅ 僅測試用 |
| 報價源 | `make_quote_source`（Shioaji TXF＋MDC TWN/MTWN） | ✅ 監控用 |
| 對帳 | `execution/ledger.py`＋`reconcile.py` | ⚠️ 未接券商 SDK |
| 三道鎖／急停 | `authorize_shioaji`＋`KillSwitch`（reduce_only） | ✅ |
| **整合** | 以上接成「價差 L1 引擎」 | ❌ **缺口** |

**核心缺口**：`cli.py live` 的 `LiveEngine` 是**單腿**引擎（STRATEGIES 只有單腿策略），跑不了價差；價差訊號在 `monitor_spread.py`（PAPER 記錄），價差下單在 `SpreadBroker3`（未接）。三者沒串起來。

## 二、設計架構

**路徑**：重用 `monitor_spread.py` 的循環＋`evaluate`＋狀態機，把「PAPER 記錄」換成「SpreadBroker3 下單」＋「ledger 對帳」，形成 `SpreadEngine`。

```
SpreadEngine（24/7 循環，參考 monitor_spread --daemon）
  loop:
    1. fetch 報價 → books（TXF/TWN/MTWN 委託簿）
    2. evaluate(books, baseline, pos, fx, now) → (result, decision, prices)
    3. 若 decision 觸發：
       進場 → SpreadBroker3.place_entry(3 腿 LegOrder, LegDepth)
       平倉 → SpreadBroker3 反向 3 腿（分批：min(深度,剩餘)）
    4. 對帳：ledger.log_fill(fills) ＋ reconcile（三方核對）
    5. 風控：KILL_SWITCH（reduce_only）／保證金 fail-closed／日虧上限
    6. 心跳＋狀態檔＋Telegram
```

### 關鍵映射（evaluate → SpreadBroker3）

```
evaluate 輸出 prices：
  txf/twn/mtwn 價、txf_size/twn_size/mtwn_size 深度、exec_qty、txf_code/twn_code/mtwn_code
        ↓
3 腿 LegOrder = [TXF(side,qty), TWN(side,qty), MTWN(side,qty)]   # qty=exec_qty
3 腿 LegDepth = [各腿 best_bid/best_ask/bid_size/ask_size]
        ↓
SpreadBroker3.place_entry(legs, depths) → (fills, incident)
```

### 與 PAPER 的差異

| 面向 | PAPER（現 monitor_spread） | LIVE（SpreadEngine） |
|---|---|---|
| 下單 | `append_trade` 記錄 | `SpreadBroker3.place_entry` 真單 |
| 對帳 | paper_summary 重算 | `ledger`＋`reconcile` |
| 風控 | 無 | KILL_SWITCH＋保證金＋日虧 |
| 三道鎖 | 無 | production＋mode=live＋confirm-live＋ENABLE_LIVE_TRADING |

## 三、里程碑（可驗證）

### M0：價差下單映射層（paper）
- 新增 `broker/spread_engine.py`：把 `evaluate` 的 `prices` → 3 腿 `LegOrder`＋`LegDepth`，呼叫 `SpreadBroker3`。
- 測試：`prices → legs/depths` 映射正確（口數、方向、深度）。
- 交付：`spread_engine.py`＋`test_spread_engine_mapping`。

### M1：SpreadEngine 循環（paper，回放一致）
- 新增 `engine/spread_engine.py`：24/7 循環（fetch→evaluate→paper 下單→狀態機）。
- 用 **raw archive 回放**，驗證與現 `monitor_spread.py` 的 PAPER 進出場**一致**（同 Z、同分批）。
- 測試：`test_spread_engine_replay_parity`。
- 交付：`spread_engine.py`＋回放對照測試。

### M2：SpreadEngine 接 SpreadBroker3（simulation）
- `spread_engine.py` 加「live 下單路徑」：decision 觸發 → `SpreadBroker3.place_entry`（Shioaji simulation＋SOR test）。
- `ledger` 接 fills，`reconcile` 對帳。
- 測試：simulation 環境跑「開倉→平倉」全鏈路（不含真錢）。
- 交付：下單路徑＋對帳＋`test_spread_engine_sim_roundtrip`。

### M3：風控＋三道鎖＋fail-safe
- 接 `KillSwitch`（reduce_only 平倉）、保證金 fail-closed（`place_market_order` 已具）、日虧上限、runner lock。
- 三道鎖：`production:true`＋`mode=live`＋`--confirm-live`＋`ENABLE_LIVE_TRADING=true`。
- 測試：KILL_SWITCH 急停、對帳失敗停新單、保證金不足拒單（fail-closed）。
- 交付：風控整合＋fail-closed 測試。

### M4：實盤啟動＋監管（L3 決策）
- 開三道鎖 → 啟動 `SpreadEngine`（production）。
- 首筆範圍：1 TXF : 1 TWN + 8 MTWN（混合腿）。
- L2（AI）監管：監看／對帳／診斷／報告／提 PR；L3（人）：KILL_SWITCH＋Telegram「KILL」遠端急停。
- 交付：實盤啟動 runbook＋監管 SOP。

## 四、不變的安全約束

1. 送單唯一出口 = `SpreadBroker3`（3 腿）→ 各腿 `broker.place_market_order`（含 reduce_only 風控）。
2. KILL_SWITCH：只准平倉、禁開新倉（已修 reduce_only）。
3. 對帳失敗 → 停新單（fail-closed），不盲補。
4. AI（L2）絕不下單、不改 config、不改口數；實盤開關由 L3 執行。
5. 無人值守：任何異常先安全處置再通知；恢復需 flat＋對帳一致＋自檢通過。

## 五、預估工作量（粗估）

| 里程碑 | 內容 | 估 |
|---|---|---|
| M0 | 映射層＋測試 | 0.5 天 |
| M1 | 循環＋回放一致 | 1 天 |
| M2 | simulation 下單＋對帳 | 1–2 天 |
| M3 | 風控＋三道鎖＋fail-safe | 1 天 |
| M4 | 實盤啟動＋監管 | 0.5 天（含 L3 決策） |

> 合計約 4–5 天開發＋測試；之後才談「開三道鎖上實盤」。
