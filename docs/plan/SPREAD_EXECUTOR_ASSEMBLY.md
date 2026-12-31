# 價差執行器組裝——設計

> 建立：2026-12-31 ｜ 目的：把現有零件接成「2 條線＋單一持倉＋平倉同步」的執行器，接在 `monitor_spread.py` 現有循環上（不重寫）。

## 一、需求（使用者定案）

| 面向 | 內容 |
|---|---|
| 模式 A（自動化） | 進場 \|Z\|=2、出場 \|Z\| 收斂 1.5 |
| 模式 B（人為單次） | 使用者給「進場 Z」＋「平倉 Z」 |
| 共同流程 | 雙邊保證金驗證 → 可執行口數計算 → 3 腿下單 → 待訊號 → 平倉 → 帳務 |
| 單一持倉 | 兩模式互斥，同一時間只能一個在執行 |
| 平倉同步 | 手機 APP 平倉 → 查詢知道 → 重啟監聽 |

## 二、現有零件（全數已存在，不需重寫）

| 零件 | 檔案 |
|---|---|
| 訊號（進出場判定） | `monitor/signal.py:decide_signal` |
| 執行評估（深度/換月/分批） | `monitor/executable.py:evaluate` |
| 循環（24/7） | `scripts/monitor_spread.py --daemon` |
| 3 腿下單 | `broker/spread_broker3.py:SpreadBroker3` |
| TXF 下單 | `broker/shioaji.py:ShioajiBroker` |
| TWN/MTWN 下單 | `broker/sor.py:SorBroker`（本次已完成） |
| 對帳 | `execution/ledger.py`＋`reconcile.py` |
| 風控三件 | `execution/guards.py`（KillSwitch/RunnerLock/OrderRateLimiter） |
| 保證金＋口數 | `scripts/margin_check.py`＋`margin_sizing.py` |
| 查未平倉 | `QINVF`（今日已驗證） |

## 三、設計

### 1. 組裝點：monitor_spread.py 加「下單層」

現有 step() 的進出場是 `append_trade`（PAPER 記錄）。加一個「下單層」抽換：

```
decision 觸發（進場/平倉）
   ├─ paper（現有）：append_trade + save_position
   └─ live（新增）：SpreadBroker3.place_entry(3 腿) + ledger.log_fill + save_position
```

### 2. 模式 A/B：參數化 decide_signal（不改邏輯）

`decide_signal` 已有 `entry_z_thresh`＋`exit_reversion` 參數：

| 模式 | entry_z_thresh | exit_reversion |
|---|---|---|
| A（自動） | 2.0 | 1.5 |
| B（單次） | 你指定的進場 Z | 進場 Z − 平倉 Z |

→ 模式 B 只是「用不同參數呼叫同一個 `decide_signal`」，零邏輯改動。

### 3. 單一持倉（互斥）

- `position.json`（state=flat/long/short）＋ `RunnerLock(mode="spread")`。
- 兩模式共用同一 `position.json`，有倉時另一模式不進場（`evaluate` 已檢查 state）。

### 4. 平倉同步（手機 APP 平倉後重啟）

每輪（step）新增一步：
```
查 QINVF 真實未平倉
  ├─ 本地 position.json 有倉、QINVF 無倉 → 你手機平倉了
  │    → 更新 position.json=flat、清 remaining → 重啟監聽
  └─ 一致 → 不動作
```

### 5. 執行前 gate（雙邊保證金＋口數，未達標不執行）

進場/平倉前的 gate 順序：
```
1. 雙邊保證金驗證（margin_check 的多幣別約當台幣）
2. 可執行口數計算（margin_sizing，安全緩衝）
3. KILL_SWITCH（reduce_only：平倉放行、開倉擋）
4. 才送 SpreadBroker3.place_entry
```

## 四、關鍵決策

1. **不新寫引擎**：直接在 `monitor_spread.py` 加下單層，循環/狀態機/評估全部沿用。
2. **模式 B 不新寫策略**：只是 `decide_signal` 的參數不同。
3. **單一持倉＝既有 position.json＋RunnerLock**：不另建互斥機制。
4. **平倉同步＝既有 QINVF 查詢**：每輪比對，不新增下單路徑。

## 五、里程碑

| # | 內容 | 驗證 | 估 |
|---|---|---|---|
| E1 | 下單層抽換：`evaluate prices → 3 腿 LegOrder/LegDepth → SpreadBroker3.place_entry`（paper 分支不動） | 映射單元測試 | 0.5 天 |
| E2 | live 下單分支＋ledger 對帳（production 才走，simulation 驗證） | simulation 開倉→平倉 | 0.5 天 |
| E3 | 模式 B 參數化：Telegram 指令「進場 Z＋平倉 Z」→ 存參數 → evaluate 用 | 單元測試 | 0.5 天 |
| E4 | 平倉同步：每輪查 QINVF 比對 position.json | 模擬「手機平倉」測試 | 0.5 天 |
| E5 | 執行前 gate（保證金＋口數＋KILL_SWITCH）接線 | fail-closed 測試 | 0.5 天 |
| E6 | 實盤啟動＋監管 | runbook | L3 決策 |

> 合計約 2.5–3 天開發＋測試（都是接線，非重寫零件）。
