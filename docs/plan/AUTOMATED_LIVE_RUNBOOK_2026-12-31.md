# 自動化實盤（第一條線）Runbook — 2026-12-31

> 對象：L3（人）。用途：開三道鎖 → 啟動 L1 自動化引擎 → 監看 → 急停。
> L2（AI）只監看對帳報告、不開鎖、不下單、不讀憑證。

---

## 0. 角色界線（不變）

| 角色 | 職責 |
|---|---|
| L1 引擎 | 訊號 → 3 腿下單 → 平倉（`monitor_spread.py --daemon`） |
| L2 AI | 只讀報告＋提 PR，**絕不下單、不改 config、不開三道鎖、不讀憑證** |
| L3 人 | 開關三道鎖、啟動、逐字核准下單、急停 KILL_SWITCH |

---

## 1. 前置確認（2026-12-31 已查證，全部 OK）

| 檢查 | 現況 |
|---|---|
| `data/sgx/position.json` 持倉 | `state: flat`（無持倉）✅ |
| `KILL_SWITCH` 檔案 | 不存在（未急停）✅ |
| `config/config.yaml` production | `false`（未開）✅ |
| `.env` ENABLE_LIVE_TRADING | `false`（未開）✅ |

---

## 2. 三道鎖（L3 逐項開）

> 實際「實體檔案」只有兩道；第三道（confirm_live＋mode=live）已由程式碼內建（`live_brokers.py` 強制 `config.mode="live"`＋`connect(confirm_live=True)`）。

### 鎖 1：`config/config.yaml`（TXF 腿的真錢開關）

| 行 | 現在 | 改為 |
|---|---|---|
| 10 | `mode: backtest` | `mode: live`（建議改，雖被程式碼覆蓋，保持自洽） |
| 159 | `simulation: true` | `simulation: false` |
| 160 | `production: false` | `production: true` |

> 第 159/160 兩行**必須恰一項 true**，程式會檢查（`shioaji_simulation`）。

### 鎖 2：`.env`（全域＋SOR 腿開關）

| 行 | 現在 | 改為 |
|---|---|---|
| 11 | `ENABLE_LIVE_TRADING=false` | `ENABLE_LIVE_TRADING=true` |

### 鎖 3：程式內建（不需人改）

- `live_brokers.py`：`config.mode = "live"`＋`connect(confirm_live=True)`。
- `authorize_shioaji()`：production 時強制要求 mode=live＋confirm_live＋ENABLE_LIVE_TRADING=true。
- `SorBroker(env="prod")`：SOR 正式環境也要求 ENABLE_LIVE_TRADING=true。
- **fail-closed**：production 未開 → `build_live_brokers` 直接拒絕，避免「TXF 模擬＋TWN/MTWN 真單」單腿曝險。

---

## 3. 啟動

```
cd tw-futures-trader
.\.venv\Scripts\python.exe scripts\monitor_spread.py --daemon
```

---

## 4. 確認進入 LIVE（關鍵！）

啟動後 stdout 必須出現這行：

```
LIVE 模式：3 腿 broker 已建立（TXF Shioaji + TWN/MTWN SOR）
```

- 若出現 `LIVE broker 建立失敗：...` → 開鎖不完整，程式**自動退回 paper**（不下真單），請回頭檢查第 2 節。
- 若完全沒看到 LIVE 字樣 → `ENABLE_LIVE_TRADING` 沒設對。

---

## 5. 監看（L2 只做這部分）

| 項目 | 位置/方式 |
|---|---|
| 即時訊號 | `reports/sgx/spread_signal.json`（z/spread/position） |
| 進出場通知 | Telegram（進場/平倉/gate 阻擋/LIVE 成交） |
| 保證金 | 子代理每 30 分雙邊檢核＋Telegram 告警 |
| 對帳 | `execution/ledger.py` 訂單 + `reconcile.py` |

---

## 6. 急停 KILL_SWITCH

**觸發**：在 `tw-futures-trader/` 目錄建立檔案 `KILL_SWITCH`，內容寫原因：

```
echo "手動急停：行情異常" > KILL_SWITCH
```

**效果**：`execution_gate` 立即擋「開新倉」，但**放行平倉**（`reduce_only=True`）。

**恢復**：

```
del KILL_SWITCH
```

---

## 7. 誠實標註（風險，非阻斷）

1. **3 腿自動化尚未端到端實盤驗證**：今天只驗證過 SOR 單腿（1 口 MTWN 來回）＋12/28 的 TXF/TWN 兩腿手動。`SpreadBroker3` 驅動的「TXF＋TWN＋MTWN 三腿一起自動下單」只在 mock 單元測試驗證過，未在實盤/simulation 端到端跑過。
   - 建議：先開 `simulation: true`（鎖 1 反向）跑一輪 `--daemon`，確認 3 腿組單與對帳，再開 production。
2. **`execution_gate` 的 `margin_sufficient` 仍是佔位 `True`**：實際保證金保護已有兩層——①`place_market_order` production fail-closed（查 available_margin 拒單）②保證金子代理每 30 分雙邊檢核。第三層「執行前即時雙邊驗證」尚未接 `margin_status.txt`。

---

## 8. 首筆實盤範圍

- 混合腿：**1 TXF : 1 TWN + 8 MTWN**
- 進場：\|Z\| ≥ 2（模式 A 自動化）
- 出場：\|Z\| 收斂 1.5
- 單一持倉：`position.json`＋`RunnerLock` 互斥
