# 從零到上線：永豐 Shioaji 開通指南

> 給「還沒開期貨戶、還沒簽 API 約定書」的人。
> 這份文件把**外部流程**（開戶、簽署、API Key、CA）與**本機驗證**分開，
> 讓你可以先在本機把系統跑熟，等帳號好了再無痛接上。

---

## 先講結論：你現在就可以做什麼

**完全不需要永豐帳號**：

| 現在就能做 | 指令 |
|---|---|
| 用合成行情回測 | `python -m tw_futures backtest --days 40` |
| 用 CSV 回測 | `python -m tw_futures backtest --source csv --days 30` |
| 離線重播，驗證 paper/live 引擎 | `python -m tw_futures replay --days 5` |
| 測試 Kill Switch | `touch KILL_SWITCH` 後跑 `replay` |
| 看交易過程/訊息 | 跑完 `replay` 後 `python -m tw_futures dashboard --open` |
| 測試 Telegram 通知 | 設定 `TELEGRAM_BOT_TOKEN` / `TELEGRAM_CHAT_ID` 後 `replay --notify` |
| 寫新策略、改風控參數、跑測試 | `pytest -q` |

`replay` 會把歷史 1 分 K 拆成 tick，完整跑過：
K 棒聚合 → 策略訊號 → 風控 → 模擬成交 → SQLite 日誌 → 收盤平倉。
**除了「真實行情」與「真實券商回報」之外，其他邏輯都驗證到了。**

---

## 三個階段（不要跳級）

```
階段 A：本機驗證（現在）        階段 B：Shioaji 模擬環境        階段 C：正式環境
backtest / replay          →     API Key + 模擬帳號        →     CA + 真錢
模擬成交、SQLite、通知            送單到永豐模擬環境              1 口起步
```

- 階段 A：不需要任何帳號。
- 階段 B：需要**證券戶 + API Key**；期貨模擬下單建議先確認期貨 API 權限。
- 階段 C：需要**期貨戶 + 期貨 API 約定書 + CA 憑證**。

---

## 步驟 1：開立永豐證券戶（若已有可跳過）

- 線上開戶：<https://www.sinotrade.com.tw/openact?strProd=0254&strWeb=0684&s=013299&utm_source=shioaji>
- 準備：身分證、第二證件、本人銀行帳戶
- 這是**證券戶**，是申請 API Key 與登入 Shioaji 的基礎。

## 步驟 2：加開期貨交易帳戶

股票期貨屬於期貨商品，**必須有期貨帳戶**才能下單。

- 可透過永豐線上／臨櫃加開「期貨交易帳戶」
- 期貨商會請你填寫交易經驗／知識相關文件（依券商規定）
- 需要約定出入金銀行帳戶
- 樂觀估計：1–3 個工作天（依券商審核）

> 只有證券戶、沒有期貨戶 → 可以登入 Shioaji、看行情，但**不能交易股票期貨**。

## 步驟 3：簽署 API 約定書（兩個都要）

| 用途 | 簽署頁 |
|---|---|
| 證券 API | <https://www.sinotrade.com.tw/newweb/signCenter/S_openAPI/> |
| 期貨／選擇權 API | <https://www.sinotrade.com.tw/newweb/signCenter/F_openApi/> |

> 簽署頁只負責「簽約」，**不會發 API Key**。Key 要在下一步的 API 管理頁建立。

## 步驟 4：建立 API Key / Secret Key

到 [API 管理頁](https://www.sinotrade.com.tw/newweb/PythonAPIKey/)：

1. 點「新增 API KEY」
2. 手機或 Email 二階段驗證
3. 設定：
   - **權限**：Market / Data、Account、Trading（要下單就要勾 Trading）
   - **環境**：先只勾「模擬環境」，確定要實盤再開「正式環境」
   - **IP 白名單**：建議填你電腦的對外 IP（提高安全）
   - **到期日**：建議設 3–6 個月後
4. 建立成功後會顯示 **API Key** 與 **Secret Key**
   - ⚠️ Secret Key **只會顯示一次**，請立刻存進 `.env` 或密碼管理器
   - 不要把 Key 貼到對話、共筆、截圖或 GitHub

## 步驟 5：本機設定

```bash
cd tw-futures-trader
cp .env.example .env
# 編輯 .env，填入 SJ_API_KEY / SJ_SEC_KEY
python -m tw_futures doctor
```

`doctor` 應顯示 API Key/Secret 已設定。此時先**不要**開 `production`。

## 步驟 6：Shioaji 模擬環境（不花錢、不送真單）

`config/config.yaml`：

```yaml
data:
  source: shioaji
shioaji:
  simulation: true
  production: false
```

依序執行：

```bash
# 1) 確認契約解析（2330 → QFF 或 CDF、乘數、到期日）
python -m tw_futures contracts

# 2) 模擬交易：即時行情 + 本地模擬成交（不送單到券商）
python -m tw_futures paper --duration 3600

# 3) 送「模擬單」到永豐模擬環境（會出現在模擬帳號，不動真錢）
python -m tw_futures live
```

模擬環境的用途：
- 驗證登入、行情訂閱、下單格式、成交回報是否正常
- 驗證你的策略在**真實 tick 節奏**下的行為
- 驗證斷線、跨日、收盤平倉

## 步驟 7：CA 憑證（只有正式環境需要）

從 API 管理頁下載 CA 憑證（跨平台版 `.pfx`），在 `.env` 設定：

```ini
SJ_CA_PATH=/absolute/path/to/Sinopac.pfx
SJ_CA_PASSWD=你的CA密碼
```

模擬環境**不需要** CA；正式環境下單時，Shioaji 會要求憑證已啟用。

## 步驟 8：正式上線（真錢）

```ini
# .env
ENABLE_LIVE_TRADING=true
```

```yaml
# config/config.yaml
shioaji:
  simulation: false
  production: true

risk:
  equity: 300000      # 實際可用資金
  max_position_contracts: 1
```

```bash
python -m tw_futures live --confirm-live
```

三道開關（`production: true` + `ENABLE_LIVE_TRADING=true` + `--confirm-live`）
缺一不可。建議第一個月只做 1 口，每天收盤後對帳。

---

## 費用與資金概念（先有心理準備）

| 項目 | 估算 |
|---|---|
| 開戶 | 免費 |
| API / 行情 | Shioaji API 免費（有流量限制） |
| 手續費 | 每口單邊約 NT$20–50（議價） |
| 期貨交易稅 | 契約金額 × 0.00002，買賣各一次 |
| 保證金（台積電期貨 CDF） | 約 40 萬/口（以 1,500 元 × 2,000 股 × 13.5% 估） |
| 保證金（小型台積電 QFF） | 約 2 萬/口（100 股） |
| 建議起步資金 | 至少能承受 3–5 次停損，且不影響生活 |

> 保證金與價格會變動，請以[期交所公告](https://www.taifex.com.tw/cht/5/stockMargining)為準。

---

## 常見卡點 FAQ

**Q：只有證券戶可以先用 Shioaji 嗎？**
A：可以登入、抓行情、做資料回補；但要交易股票期貨仍需期貨帳戶與期貨 API 簽署。

**Q：API Key 建好了，但下單一直失敗？**
A：先檢查 Key 的權限是否勾了 `Trading`、環境是否勾了對應的「模擬/正式」、以及期貨約定書是否簽署完成。

**Q：模擬環境需要 CA 嗎？**
A：不需要；CA 是正式環境下單才要。

**Q：模擬環境的行情是真實的嗎？**
A：Shioaji 模擬環境的行情為即時行情（交易時段內），但成交是模擬帳號內的模擬撮合。

**Q：我能不能先用 replay 就好？**
A：可以，而且建議先跑 replay 一到兩週，確認程式行為符合預期，再去開戶。

**Q：Secret Key 忘了怎麼辦？**
A：刪掉舊 Key、重新建一個；Secret 無法查回。

---

## 安全檢查（每次改設定後）

- [ ] `.env` 沒有被 commit（本專案 `.gitignore` 已排除）
- [ ] API Key 設了 IP 白名單與到期日
- [ ] `production: false` 時，`simulation` 為 `true`
- [ ] 正式環境才下載 CA，且 CA 密碼沒有寫進程式碼
- [ ] 實盤前演練過 Kill Switch（`touch KILL_SWITCH`）
- [ ] 實盤前確認 `max_position_contracts` 與 `max_daily_loss_pct` 是你能承受的金額

---

## 建議時程

| 週次 | 做什麼 |
|---|---|
| 第 1 週 | 本機 backtest + replay，看懂每個參數 |
| 第 2 週 | 開證券戶／期貨戶、簽署、建 API Key（等審核） |
| 第 3 週 | Shioaji 模擬環境 `paper` + `live`（模擬單） |
| 第 4–8 週 | paper 模式持續運行、修正 bug、觀察策略 |
| 第 9 週起 | 正式環境 1 口，逐週檢視；虧損 > 保證金 10% 就停 |

**止損點**：如果 8 週後你仍無法穩定跑完一個交易日、或模擬績效扣成本後明顯為負，
先不要上實盤——回到策略與參數研究。

---

## 相關連結

- 永豐 Shioaji 官方文件：<https://sinotrade.github.io/>
- Shioaji 開戶／API 管理：<https://www.sinotrade.com.tw/newweb/PythonAPIKey/>
- 期交所股票期貨規格：<https://www.taifex.com.tw/cht/2/sTF>
- 保證金一覽表：<https://www.taifex.com.tw/cht/5/stockMargining>
- 本專案使用說明：[`../README.md`](../README.md)
- 架構與路線圖：[`ARCHITECTURE.md`](ARCHITECTURE.md)
