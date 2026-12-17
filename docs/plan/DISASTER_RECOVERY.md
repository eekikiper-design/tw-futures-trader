# 災難復原／換機遷移計畫（價差自動交易系統）

> 目的：電腦故障、送修、更換時，能把「自動交易系統」快速搬到另一台機器。
> 最後更新：2026-12-17

---

## 一、完整盤點（什麼在哪、是否已備援）

| # | 項目 | 位置 | 在 git？ | 備援方式 |
|---|---|---|---|---|
| 1 | **程式碼**（repo） | `default-workspace\tw-futures-trader` | ✅ 是（但**需 push**） | `git push` 到 GitHub |
| 2 | **spf-twn**（MDC/SOR 橋接） | `default-workspace\spf-twn` | ❌ 否 | 整包複製／加密壓縮 |
| 3 | **.env**（API key/Telegram token） | `tw-futures-trader\.env` | ❌ 否（gitignored） | 加密備份 |
| 4 | **spf-twn/config.json**（海期帳密） | `spf-twn\config.json` | ❌ 否 | 加密備份 |
| 5 | **Shioaji CA 憑證** `Sinopac.pfx` | `C:\ekey\551\P120999583\S\Sinopac.pfx` | ❌ 否 | 複製備份（或換機後用 eKey 重新申請） |
| 6 | **SinoPacSorApiCA.dll**（海期 CA） | `spf-twn\` 內 | ❌ 否（隨 spf-twn） | 隨 spf-twn 一起 |
| 7 | **歷史資料** `data/`（約 1 GB） | `tw-futures-trader\data` | ❌ 否（gitignored） | 複製（或重新下載） |
| 8 | **監控產出** `reports/` | `tw-futures-trader\reports` | ❌ 否 | 可選（非必要） |
| 9 | **Python venv** `.venv` | `tw-futures-trader\.venv` | ❌ 否 | 重建（`pip install -r requirements.txt`） |
| 10 | **DSH profile**（排程任務） | DSH 設定 | ❌ 否 | 重新建立排程（見 §三） |
| 11 | 台股動能 repo `tw-stock-momentum` | `default-workspace\tw-stock-momentum` | ✅ 是（獨立 repo） | `git push`（支線，非關鍵） |

---

## 二、備援策略（定期做）

### 2.1 程式碼 → GitHub（最優先）

```bash
cd default-workspace\tw-futures-trader
git push origin main
```

> 目前 **60 個 commit 未 push**，建議立刻執行。

### 2.2 敏感檔 → 加密備份（.env / config.json / Sinopac.pfx）

- 用 **7-Zip 加密壓縮**（AES-256 + 密碼），存到雲端或隨身碟：
  - `tw-futures-trader\.env`
  - `spf-twn\config.json`
  - `C:\ekey\551\P120999583\S\Sinopac.pfx`
  - `spf-twn\`（整包）

### 2.3 spf-twn 整包 → 複製備份

`spf-twn` 不是 git repo，要**整包複製**（含 DLL、runtime、config）。

### 2.4 歷史資料 data/ → 複製（或接受重新下載）

`data/` 約 1 GB，可複製到外接硬碟；或接受「換機後重新下載」（TXF 用 Shioaji、TWN 用 SGX tick、月營收用 MOPS）。

---

## 三、換機重建步驟（checklist）

假設新電腦已裝好 Windows + DeepSeek Harness，從頭重建：

1. **裝 Python 3.12 + git**（或沿用 DSH 附的）。
2. **clone repo**：
   ```bash
   git clone https://github.com/eekikiper-design/tw-futures-trader.git
   ```
3. **建 venv + 裝套件**：
   ```bash
   cd tw-futures-trader
   python -m venv .venv
   .venv\Scripts\python -m pip install -r requirements.txt
   ```
   （若 repo 內沒有 `requirements.txt`，需先補一份；見 §四待辦）
4. **還原敏感檔**（從加密備份解壓）：
   - `.env` → `tw-futures-trader\.env`
   - `config.json` → `spf-twn\config.json`
   - `Sinopac.pfx` → 放回 `C:\ekey\...\` 或改 `.env` 的 `SJ_CA_PATH`
5. **複製 spf-twn** 整包到 `default-workspace\spf-twn`。
6. **複製 data/**（或跳過、重新下載）。
7. **建 `.shioaji_env/`** 沙箱目錄（`run_monitor.cmd` 會自動建）。
8. **還原 DSH 排程**（在 DSH 介面重建）：
   - 保證金檢核子代理：每 30 分（`margin_check.py --live`）。
   - 價差日報複核子代理：每天 08:05。
9. **啟動監控**：雙擊 `scripts\run_monitor.cmd`。
   > ⚠️ **重要**：監控要用 `run_monitor.cmd` 的「獨立 cmd 視窗」跑，**不要掛在 DSH 的 background job**——
   > DSH 每次重啟（更新/換機）都會殺掉 session 的 background job（2026-12-17 已實測 3 個監控程序被殺）。
   > `run_monitor.cmd` 開的是獨立視窗，DSH 重啟不受影響。
10. **驗證**：開網頁 `http://127.0.0.1:8791/sgx/txf_vs_twn_live.html` + 收 Telegram。

---

## 四、待辦（補強備援，未完成）

- [ ] **push 60 個 commit**（已於 2026-12-17 完成，`ahead 0`）。
- [ ] 補 `requirements.txt`（鎖定 shioaji/pandas/yaml/pytest 版本）。
- [ ] 把 `spf-twn` 也納入版本控制（或獨立 git repo，注意不要 commit config.json）。
- [ ] 加密備份敏感檔（.env / config.json / Sinopac.pfx）。
- [ ] 驗證換機流程（有空時在另一台機器實跑一遍）。
- [ ] **上實盤前**：`run_monitor.cmd` 設成 **Windows 開機自動啟動**（啟動資料夾捷徑，或工作排程器「登入時執行」），讓重開機自動恢復監控。

---

## 五、最壞情況的最低還原

若什麼備份都沒有，至少要能從「帳密 + 憑證」重來：

1. **永豐 API key/secret + CA 憑證**（可向永豐重新申請）。
2. **海期 API 帳密**（向營業員要）。
3. **Telegram bot token**（可重建 bot）。
4. 程式碼在 GitHub（若已 push）。

> 核心資產 = 程式碼（GitHub）+ 帳密憑證（加密備份）。這兩樣保住，就能重建一切。

---

## 六、憑證與金鑰完整盤點（換機必備）

| 憑證/金鑰 | 位置 | 用途 | 換機還原方式 |
|---|---|---|---|
| Shioaji API key / secret | `tw-futures-trader\.env` | 台指期行情＋下單 | 複製 .env，或向永豐重新申請 |
| Shioaji CA 憑證 | `C:\ekey\551\P120999583\S\Sinopac.pfx`（密碼在 .env） | 下單簽署 | 複製 pfx＋密碼，或用 eKey 重新申請 |
| SinoPacSorApiCA.dll | `spf-twn\` | 海期下單簽署 | 隨 spf-twn 整包 |
| 海期 MDC/SOR 帳密 | `spf-twn\config.json` | 富台指行情＋下單 | 複製 config.json，或向營業員要 |
| Telegram bot token + chat_id | `tw-futures-trader\.env` | 訊號／通知 | 複製 .env，或重建 bot |
| FinMind token | `tw-futures-trader\.env`、`tw-stock-momentum\.env` | 台股資料（支線） | 複製 .env |
| Gemini API key | `.env` | （預留） | 複製 .env |

> 以上全部 = 一個加密壓縮包就夠（.env + config.json + Sinopac.pfx + spf-twn 整包）。

---

## 七、持倉中狀態移轉（關鍵）

**最重要的認知：真實持倉不在本機，在券商系統裡。電腦掛了不會失去持倉。**

| 狀態 | 存在哪 | 換機如何移轉 |
|---|---|---|
| **真實持倉（實盤部位）** | ✅ 券商系統（Shioaji/SorAPI） | 換機後登入 → `list_positions` 重新同步（`ShioajiBroker.sync_positions()` 已實作，會自動接回既有持倉） |
| Paper 持倉（模擬部位） | `data/sgx/position.json` | 複製檔案（若要保留模擬記錄） |
| Paper 交易記錄 | `reports/paper/paper_trades.csv` + `paper_summary.json` | 複製檔案 |
| 監控 5 分棒 | `data/sgx/spread_monitor.csv` | 可選（可重新累積） |
| W10 baseline（mean/std） | 由 `data/` 1分K 重算 | 複製 data/ 或重算 |

**換機時「持倉中」的處理流程**：

1. **真實持倉**：換機後重新登入 Shioaji/SorAPI → 呼叫 `list_positions` → 引擎自動接回（不需任何本機檔案）。
2. **Paper 持倉**：複製 `position.json` + `paper_trades.csv`（模擬記錄，非關鍵）。
3. **重新對齊**：`sync_positions()` 會把真實持倉與本地狀態對齊（沿用停損/停利/進場時間）。

> ⚠️ 唯一要小心的：換機當下若有**真實持倉**，新機器啟動時引擎會自動 `sync_positions` 接回，
> 但要確認「停損價」有同步（`sync_positions` 已保留本地 stop_price，若本地檔案沒複製，需重新設停損）。
