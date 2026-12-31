# 台灣股票期貨自動交易系統（tw-futures-trader）

> 目前版本 **v1.39.0**（public repo）｜[Windows 遷移指南](docs/MIGRATION_WINDOWS.md)

以 **Python + 永豐金證券 Shioaji API** 實作的台灣股票期貨自動交易骨架：
回測 → 模擬交易 → 小資金實盤，一本專案從頭走到尾。

> 📌 **台指 vs 富台指價差套利**：主要策略為「TXF 台指期 vs TWN 富台指」跨市場價差（進場 |Z|>2.5、出場即時 Z 收斂進場Z±1.5）。富台指即時報價需 Windows 的永豐 MDC 行情 API，詳見 [MIGRATION_WINDOWS.md](docs/MIGRATION_WINDOWS.md)。

> ⚠️ **風險聲明（請先讀）**
> 本專案是**程式骨架與教學範例**，不是投資建議、不保證獲利。
> 期貨交易具高槓桿特性，可能損失全部本金甚至更多。任何回測績效都不代表未來表現。
> 第一次實盤前，請務必先跑模擬環境至少 4–8 週，並從**最小口數**開始。
> 作者/開發者不對任何交易損失負責。

---

## 這個專案是什麼

| 是 | 不是 |
|---|---|
| 單機、可讀、可測試的 Python 交易骨架 | 機構級微服務 / Kafka / K8s 架構 |
| 風控優先：所有訊號都要先過 RiskManager | 保證賺錢的策略 |
| 含回測、模擬盤、實盤三種模式 | 高頻 / 毫秒級交易系統 |
| 以 Shioaji 1.7.x 官方 API 為介面 | 支援多家券商（目前只做永豐） |
| 可替換策略、資料源、券商 | 內建 AI 預測模型 |

本專案延續 `~/.openclaw/workspace/trading-system/` 的先前研究：
Gemini 2.5 Pro 的完整藍圖是「終極北極星」，GLM-5.1 的評估則指出
**「規模錯位、順序倒置」**，並建議先做「Python 單機 + shioaji + 風控優先」的
第一階段。這個 repo 就是那份修正路線的 **Phase 1 可執行版本**。

---

## 功能特色

- **三種模式**：`backtest`（離線回測）、`paper`（Shioaji 即時行情＋本地模擬成交）、`live`（真實下單，含多道安全開關）
- **資料源可替換**：內建合成行情（免帳號）、CSV、Shioaji 1 分 K（自動 29 天分段）
- **事件驅動回測**：bar 收盤產訊號 → 下一根開盤成交，避免偷看未來；停損停利用 K 棒高低點模擬
- **完整風控層**：單筆風險預算、保證金使用上限、單一標的口數上限、單日虧損上限、開收盤緩衝、到期換月、漲跌停追價保護
- **模擬撮合含成本**：手續費、期貨交易稅、滑價
- **績效報告**：總報酬、年化、Sharpe、Sortino、Calmar、最大回撤、勝率、獲利因子、期望值、最大連續虧損
- **Walk-forward 分析**：樣本內網格搜尋 → 樣本外驗證 → 參數穩定度，用滾動窗口檢查策略是否只是過擬合
- **多策略比較**：內建「均線趨勢」「布林均值回歸」「PBD 拍賣結構」「Market Profile 80%」「ORB」「區間反轉」「RSI/KD/MACD」七個家族，同一組 WF 窗口比較 OOS 績效、日報酬相關性與等權組合
- **資料品質層**：缺 bar／重複／無效 OHLC／零成交量／日內斷層，寫入 journal 並在 dashboard 顯示
- **日報**：從 journal 產生 Markdown 日報，寫入 reports 表，dashboard 可直接閱讀
- **交易日誌**：SQLite 記錄 runs / decisions / orders / fills / trades / equity / data_quality / reports（可稽核）
- **本機監控面板**：唯讀 Web dashboard，看即時狀態、Run 資訊、權益/回撤、交易/決策/委託/成交、研究結果、資料品質、日報與系統訊息；錯誤會亮紅燈
- **Runner 鎖**：同一時間只能有一個 paper/live，防止重複下單；啟動失敗可重試
- **即時串流品質監控**：tick/bar stale、缺 bar、重複、亂序、無效 OHLC；critical 時禁止新進場
- **通知**：可選 Telegram（環境變數設定即可）
- **Kill Switch**：專案根目錄出現 `KILL_SWITCH` 檔案即強制平倉停機
- **測試**：167 項單元/整合測試，涵蓋契約規格、風控、撮合、回測、Shioaji 轉接

---

## 系統架構

```
                    ┌──────────────────────────────┐
                    │        config/config.yaml     │
                    └──────────────┬───────────────┘
                                   │
   ┌───────────────┐   ┌───────────▼────────────┐   ┌──────────────────┐
   │  DataFeed     │   │   BacktestEngine /      │   │  Strategy        │
   │ synthetic │csv│──▶│   LiveEngine            │◀──│  ma_cross (範例) │
   │ shioaji       │   │  （事件迴圈）            │   │  可自行擴充       │
   └───────────────┘   └───────────┬────────────┘   └──────────────────┘
                                   │
                     ┌─────────────▼─────────────┐
                     │  RiskManager（否決層）      │
                     │  口數/保證金/單日虧損/時段   │
                     └─────────────┬─────────────┘
                                   │
              ┌────────────────────▼────────────────────┐
              │  Broker：PaperBroker（模擬）             │
              │          ShioajiBroker（真單）           │
              └────────────────────┬────────────────────┘
                                   │
              ┌────────────────────▼────────────────────┐
              │  SQLite 交易日誌 ＋ Telegram 通知        │
              └─────────────────────────────────────────┘
```

三種模式的事件流：

| 模式 | 行情 | 成交 | 下單 |
|---|---|---|---|
| `backtest` | 合成 / CSV / Shioaji 歷史 K 線 | PaperBroker（下一根開盤 + 滑價） | 不送券商 |
| `paper` | Shioaji 即時 tick | PaperBroker（tick 價 + 滑價） | 不送券商 |
| `live` | Shioaji 即時 tick | Shioaji 回報 | ShioajiBroker 送單（可模擬/正式） |

---

## 專案結構

```
tw-futures-trader/
├── config/config.yaml          # 所有交易參數（唯一需要改的地方）
├── .env.example                # API Key / CA 憑證範例（複製成 .env）
├── pyproject.toml
├── src/tw_futures/
│   ├── cli.py                  # 命令列入口
│   ├── config.py               # 設定載入與驗證
│   ├── constants.py            # 台期所規格常數（tick、稅、時段）
│   ├── contracts.py            # 契約規格與損益/保證金計算
│   ├── models.py               # Bar/Tick/Order/Fill/Position/TradeRecord
│   ├── data/                   # synthetic / csv / shioaji / replay / tick 聚合
│   ├── broker/                 # base / paper / shioaji / ledger
│   ├── strategy/               # base / indicators / ma_cross / mean_reversion / pbd / market_profile_80 / orb / range_reversal / rsi_kd_macd
│   ├── risk/manager.py         # 風控（核心）
│   ├── engine/backtest.py      # 回測引擎
│   ├── engine/live.py          # paper/live 引擎
│   ├── metrics.py              # 績效指標
│   ├── walkforward.py          # Walk-forward 分析（IS 選參數 → OOS 驗證）
│   ├── multi_walkforward.py    # 多策略 WF 比較（相關性 + 等權組合）
│   ├── storage.py              # SQLite 交易日誌
│   ├── dashboard.py            # 本機唯讀 Web 監控面板（http.server）
│   ├── web/dashboard.html      # 面板前端（原生 HTML/JS/Canvas，無 CDN）
│   └── notify.py               # Telegram 通知
├── tests/                      # pytest
└── docs/ARCHITECTURE.md        # 設計決策、與先前藍圖對照、路線圖
```

---

## 快速開始（不需要帳號，離線可跑）

```bash
./scripts/bootstrap.sh
make test
make manifest
```


需求：Python 3.9+（建議 3.11）、macOS / Linux。

```bash
cd tw-futures-trader

# 1) 建立虛擬環境
python3 -m venv .venv
source .venv/bin/activate

# 2) 安裝套件（含 shioaji）
pip install --upgrade pip
pip install -r requirements.txt
pip install -e .

# 3) 用內建合成行情跑回測
python -m tw_futures backtest --days 40
```

預期輸出（每次執行時間不同，數值僅供示意）：

```
開始回測：2026-09-14 ~ 2026-10-24｜mode=backtest source=synthetic ...
==============================================================
  回測績效摘要
==============================================================
  期末權益        : 971,247.81
  總報酬率        : -2.88%
  年化報酬率      : -21.73%
  最大回撤        : -3.48%
  夏普比率        : -2.01
  交易筆數        : 61
  勝率            : 37.70%
  獲利因子        : 0.77
  手續費+稅合計   : 11,252.19
==============================================================
```

> 合成資料是隨機漫步，**負期望值是正常的**——它只用來驗證程式與成本模型，
> 不代表均線策略一定無效。真正的研究請用 CSV 或 Shioaji 歷史資料。

輸出檔案會放在 `reports/backtest_<時間>/`：
`equity_curve.csv`、`trades.csv`、`metrics.json`、`summary.txt`。

---

## 還沒有永豐帳號？先用 `replay` 把整條流程跑一遍

開戶、簽署 API 約定書是外部流程，不用等它才能開發。`replay` 會把歷史 1 分 K
拆成 tick，餵給真正的 paper／live 引擎（PaperBroker 模擬成交），完整驗證：

```bash
python -m tw_futures replay --days 5
# 想放慢觀察：python -m tw_futures replay --days 2 --speed 20
```

你會看到：K 棒聚合 → 策略訊號 → 風控決策 → 模擬成交 → 收盤平倉 → 權益統計。
另外也可以測 Kill Switch（`touch KILL_SWITCH` 再跑 replay）與 Telegram（`replay --notify`）。

> replay 的買賣價是用「收盤價 ± 半個 tick」模擬，只用來驗證流程，不用來評斷策略績效。

完整的開戶 → 簽署 → API Key → 模擬下單 → 正式上線步驟，請看
[`docs/ONBOARDING.md`](docs/ONBOARDING.md)。

---

## 指令一覽

```bash
python -m tw_futures strategies          # 列出可用策略
python -m tw_futures attribution --trades reports/real_backtest/trades.csv   # 交易歸因分析
python -m tw_futures quality --symbol 2330   # 資料品質檢查
python -m tw_futures report --date 2026-11-13 # 產生日報
python -m tw_futures runner --mode paper --dry-run  # 取得 runner 鎖（不啟動）
python -m tw_futures backtest --days 40  # 回測（合成資料）
python -m tw_futures backtest --start 2026-01-01 --end 2026-06-30 --source csv
python -m tw_futures doctor              # 檢查環境與設定
python -m tw_futures dashboard --open    # 本機監控面板（交易過程 / 訊息）
python -m tw_futures contracts           # 解析股票期貨契約（需登入）
python -m tw_futures download --start 2025-01-01 --end 2026-06-30   # 下載 1 分 K
python -m tw_futures replay --days 5         # 離線重播（不需帳號，驗證 paper/live 引擎）
python -m tw_futures walkforward --days 160  # Walk-forward：樣本內找參數、樣本外驗證
python -m tw_futures compare --days 160      # 多策略比較（相關性 + 組合）
python -m tw_futures paper --duration 3600    # 模擬交易
python -m tw_futures live --confirm-live      # 實盤（多道安全開關）
```

---

## Walk-forward（避免過擬合）

「用全部歷史資料挑出最佳參數、再看同一段績效」是最常見的過擬合陷阱。
Walk-forward 的做法是：

```
時間軸 ──────────────────────────────────────────────▶
[---- 樣本內 IS：網格搜尋參數 ----][-- 樣本外 OOS：只用來驗證 --]
              ↓ 往前滾動
        [---- IS ----][-- OOS --]
                  ↓
              [---- IS ----][-- OOS --]
```

每個窗口都只用「當下看得到」的資料選參數，再用緊接的未來資料驗證；
最後把所有 OOS 段串成連續權益曲線。

```bash
python -m tw_futures walkforward --days 160 --is-days 30 --oos-days 10 --step-days 10
# 自訂網格：
python -m tw_futures walkforward --days 160 \
  --is-days 30 --oos-days 10 \
  --grid fast=5,10,20 --grid slow=20,30,60 \
  --objective sharpe --min-trades 3
```

範例輸出（8 個窗口，合成資料）：

```
   # IS 期間                 OOS 期間                參數                    IS分數   OOS報酬  OOS筆數
   1 2026-05-18~2026-06-26  2026-06-29~2026-07-10  fast=10/slow=60          1.35   -1.92%      8
   2 2026-06-01~2026-07-10  2026-07-13~2026-07-24  fast=10/slow=60         -0.58    0.28%     12
   ...
  樣本外（OOS）彙總
    總報酬率      : -4.82%
    最大回撤      : -6.93%
    夏普比率      : -1.52
    Walk-forward 效率 : -0.19
  參數穩定度
    fast      : 10(6), 5(2)
    slow      : 60(5), 30(3)
```

怎麼看：

| 指標 | 意義 | 警訊 |
|---|---|---|
| OOS 報酬 | 真正「沒看過」的績效 | 跟 IS 差很多 → 過擬合 |
| Walk-forward 效率 | OOS 年化 ÷ IS 年化 | < 0.5 或負值 → 策略不穩定 |
| 參數穩定度 | 每個窗口選到什麼參數 | 每次亂跳 → 參數沒有意義 |
| 窗口數 | 越多越可信 | 少於 4 個窗口，結論僅供參考 |

輸出檔案：`windows.csv`（每窗參數/績效）、`oos_equity.csv`、`oos_trades.csv`、
`param_stability.csv`、`metrics.json`、`summary.txt`。

> 提醒：walk-forward 只能**降低**過擬合，不能消除。OOS 也可能只是運氣好；
> 請同時看多個窗口、參數穩定度、以及手續費/滑價敏感度。

---

## 多策略比較（compare）

單一策略很容易「剛好這一段有效」。把兩個邏輯相反的策略放進同一組 WF 窗口，
看三件事：各自的 OOS 表現、日報酬相關性、以及等權組合的績效。

```bash
python -m tw_futures compare --days 160 --is-days 30 --oos-days 10 --step-days 10
# 指定策略與權重
python -m tw_futures compare --strategies ma_cross,mean_reversion --weights 0.6,0.4
```

範例輸出（120 天合成資料、4 個窗口）：

```
策略                 權重     總報酬     年化    最大回撤    夏普   筆數    勝率    WFE
ma_cross            50%     2.21%   11.66%    -5.33%   0.97    57   47.4%   1.65
mean_reversion      50%     1.73%    9.01%    -4.07%   0.78    55   65.5%   0.63

OOS 日報酬相關性
                    ma_cross  mean_reversion
ma_cross                1.00            0.12
mean_reversion          0.12            1.00

策略組合（等權）
  總報酬 1.97%｜年化 10.33%｜最大回撤 -3.64%｜夏普 1.15｜交易 112 筆
```

怎麼看：

| 觀察點 | 意義 |
|---|---|
| 相關性 < 0.3 | 才有分散效果；接近 1 代表兩個策略其實在做同一件事 |
| 組合 Sharpe / 回撤 | 是否優於任一單一策略（這才是組合的價值） |
| 個別策略 OOS | 組合好看不能掩蓋個別策略不穩 |
| 權重 | 是資金分配，會直接影響風險預算與口數 |

輸出：`strategy_metrics.csv`、`correlation.csv`、`combined_equity.csv`、
`combined_metrics.json`，以及每個策略自己的 `windows.csv` / `oos_trades.csv` 等子資料夾。

> 目前組合是「固定權重」（等權或指定），沒有動態再平衡或風險平價；等權只用來比較，不代表最佳配置。

---

## 連接永豐 Shioaji（實盤前置）

> 完整、逐步的開戶與簽署流程（含常見卡點、費用、時程）整理在
> [`docs/ONBOARDING.md`](docs/ONBOARDING.md)。以下只列與程式直接相關的設定。

> Shioaji 是永豐金證券的官方 API。**不需要把任何金鑰貼到對話或截圖中**，
> 全部放在本機 `.env` 即可。

### 步驟 1：開戶與申請

1. 開立永豐證券／期貨帳戶（需可交易期貨）：
   <https://www.sinotrade.com.tw/openact?strProd=0254&strWeb=0684&s=013299&utm_source=shioaji>
2. 簽署 API 約定書：
   - 證券：<https://www.sinotrade.com.tw/newweb/signCenter/S_openAPI/>
   - 期貨／選擇權：<https://www.sinotrade.com.tw/newweb/signCenter/F_openApi/>
3. 到「API 管理」建立 API Key / Secret Key：
   <https://www.sinotrade.com.tw/newweb/PythonAPIKey/>
   - Secret Key 只會顯示一次，請立刻保存
   - 建議設定 IP 白名單與到期日

### 步驟 2：設定 `.env`

```bash
cp .env.example .env
```

編輯 `.env`：

```ini
SJ_API_KEY=你的_API_KEY
SJ_SEC_KEY=你的_SECRET_KEY

# 只有正式環境（真實下單）才需要 CA 憑證
SJ_CA_PATH=/absolute/path/to/Sinopac.pfx
SJ_CA_PASSWD=你的_CA_密碼

# 實盤總開關（程式會同時檢查 CLI --confirm-live）
ENABLE_LIVE_TRADING=false
```

CA 憑證從 API 管理頁下載（跨平台版）。

### 步驟 3：驗證

```bash
python -m tw_futures doctor       # 檢查套件、設定、環境變數
python -m tw_futures contracts    # 確認 2330 → QFF/CDF 契約解析正確
```

### 步驟 4：模擬交易（不會下真單）

`config/config.yaml` 保持：

```yaml
data:
  source: shioaji
shioaji:
  simulation: true
  production: false
```

```bash
python -m tw_futures paper --duration 3600
```

`paper` 模式接的是 Shioaji **即時行情**，但成交與帳務由本程式模擬
（PaperBroker），**不會送單到券商**。

### 步驟 5：Shioaji 模擬環境下單（會送單到永豐模擬帳號）

把 `mode: live`，`shioaji.simulation: true`、`production: false`：

```bash
python -m tw_futures live
```

此時訂單會送到永豐的**模擬環境**，不會動用真錢。

### 步驟 6：正式環境（真實資金）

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
  equity: 300000          # 請填實際可用資金
```

```bash
python -m tw_futures live --confirm-live
```

三道開關必須同時成立：`production: true` + `ENABLE_LIVE_TRADING=true` + `--confirm-live`。
少一個就會拒絕啟動——這是刻意的設計。

---

## 設定檔說明（`config/config.yaml`）

### 交易標的

```yaml
symbols:
  - underlying: "2330"     # 標的股票代碼
    product: "QFF"          # 期貨商品代碼；QFF=小型台積電（100股）、CDF=台積電（2000股）
    multiplier: 100          # 契約單位（股）
    margin_rate: 0.135       # 原始保證金比率（依期交所公告）
    tick: null               # null = 依股價自動判定
    last_trading_date: null  # 可留 null，live 會自動從 Shioaji 取得
    base_price: 1500.0       # 只有 synthetic 模式使用
```

> 商品代碼無法從股票代碼推導（例：2330 → CD、2303 → CC），
> 不確定時把 `product` 留空，程式會用 Shioaji `futures_by_underlying()` 自動解析；
> 或執行 `python -m tw_futures contracts` 確認。

### Walk-forward

| 參數 | 預設 | 作用 |
|---|---|---|
| `is_days` | 40 | 樣本內天數（參數搜尋） |
| `oos_days` | 10 | 樣本外天數（驗證） |
| `step_days` | 10 | 每次往前滾動幾個交易日（建議等於 `oos_days`，避免 OOS 重疊） |
| `objective` | sharpe | 選參數的目標函數 |
| `min_trades` | 3 | 樣本內至少幾筆交易才納入評分 |
| `warmup_days` | 5 | 每窗先餵幾天資料暖機（不交易） |
| `anchored` | false | true = 樣本內從頭累積 |
| `grid` | fast/slow | 要搜尋的參數與候選值 |

### 策略

```yaml
strategy:
  name: ma_cross
  params:
    fast: 10
    slow: 30
    atr_period: 14
    atr_stop_mult: 2.0
    take_profit_rr: 2.0
    allow_short: false
    min_bars: 35
```

### 風控（最重要）

| 參數 | 預設 | 作用 |
|---|---|---|
| `equity` | 1,000,000 | 回測/模擬起始權益 |
| `risk_per_trade_pct` | 1% | 每筆最大風險（停損距離 × 口數 ≤ 權益 × 此比例） |
| `max_position_contracts` | 3 | 單一標的最大口數 |
| `max_daily_loss_pct` | 3% | 單日虧損上限，觸發後平倉並停止當日交易 |
| `max_margin_usage_pct` | 50% | 保證金使用上限 |
| `session_start` / `session_end` | 08:50 / 13:30 | 允許交易時段 |
| `session_open_wait_min` | 5 | 開盤後緩衝（08:55 才可進場） |
| `entry_cutoff_min` | 10 | 收盤前 10 分鐘不再開新倉 |
| `flatten_at_close` | true | 收盤前強制平倉 |
| `rollover_days` | 2 | 到期前 2 天停止新倉並平倉 |
| `price_limit_pct` | 10% | 漲跌停追價保護 |

### 成本

```yaml
costs:
  fee_per_contract: 40    # 每口單邊手續費（實務約 20–50 元，議價）
  tax_rate: 0.00002       # 期貨交易稅十萬分之二，買賣各課一次
  slippage_ticks: 1       # 模擬滑價
```

> 回測請務必做成本敏感度分析：手續費從 20 元改成 50 元、滑價 1 tick 改成 2 tick，
> 看看策略是否還活著。這是區分「真策略」與「回測幻覺」最快的方法。

---

## 策略開發

目前內建六個策略家族：

| 名稱 | 邏輯 | 主要參數 | 預設 WF 網格 |
|---|---|---|---|
| `ma_cross` | 趨勢跟隨（快慢均線交叉） | fast / slow / ATR 停損 | fast 5/10/20 × slow 20/30/60 |
| `mean_reversion` | 均值回歸（布林通道） | period / num_std / ATR 停損 | period 10/20/30 × num_std 1.5/2.0/2.5 |
| `pbd_inspired` | PBD 拍賣結構（Volume Profile + 15 分方框） | box_bars / impulse_atr / box_max_atr / entry_mode | box_bars 6/8/12 × impulse_atr 1.0/1.5 |
| `market_profile_80` | Market Profile 80% 規則（前日 VA + 30 分確認） | confirmation_periods / target_mode / value_area_pct | confirmation 1/2 × target opposite/poc |
| `opening_range_breakout` | 台指期早盤 ORB（08:45–09:15） | or_minutes / stop_points / rr / min_or_atr | or_minutes 15/30/60 × min_or_atr |
| `range_reversal` | 台指期 PDH/PDL 假突破反轉 | stop_points / rr / max_breakout_bars / max_or_atr | max_breakout_bars 1/2/3 × rr |
| `rsi_kd_macd` | RSI/KD/MACD baseline（reversion/momentum） | mode / rsi_period / min_confirmations / rr | mode reversion/momentum × confirmation 2/3 |

> PBD 的規則、限制與 Phase 1 回測結果見 [`docs/strategies/pbd_inspired.md`](docs/strategies/pbd_inspired.md)。
> MP80 的規則與結果見 [`docs/strategies/market_profile_80.md`](docs/strategies/market_profile_80.md)。
> 台指期 ORB / 區間反轉結果見 [`docs/research/PHASE2B_INDEX_STRUCTURES.md`](docs/research/PHASE2B_INDEX_STRUCTURES.md)。
> RSI/KD/MACD baseline 見 [`docs/strategies/rsi_kd_macd.md`](docs/strategies/rsi_kd_macd.md)。

### 架構文件

- [C4 架構圖索引](docs/architecture/C4_ARCHITECTURE.md)
- [FeatureStore / MarketView](docs/architecture/FEATURE_STORE.md)
- [ExecutionKernel](docs/architecture/EXECUTION_KERNEL.md)
- [MonitorSnapshotBuilder / SnapshotRepository](docs/architecture/MONITOR_SNAPSHOT.md)
- [Shioaji 使用稽核](docs/research/SHIOAJI_USAGE_AUDIT.md)
- [Shioaji 資料盤點 × 資料流](docs/architecture/SHIOAJI_DATA_MAP.md)
- [OrderBook / AccountSnapshot](docs/architecture/ACCOUNT_ORDERBOOK.md)
- [AccountSnapshot 風控 Gate / 定期對帳](docs/architecture/ACCOUNT_RISK_GATE.md)
- [Shioaji Simulation Smoke Test](docs/research/SHIOAJI_SMOKE_TEST.md)
- [Fixed-margin sizing 回測比較](docs/research/SIZING_COMPARISON.md)
- [日線 × 多標的 preliminary research](docs/research/DAILY_MULTI_SYMBOL.md)
- [板塊熱力 / 龍頭輪動](docs/research/SECTOR_ROTATION.md)
- [Phase 0/1：資料補齊與 intel 子系統](docs/architecture/INTEL_SUBSYSTEM.md)
- [TWSE 類股指數 / 三大法人 adapter](docs/architecture/TWSE_DATA_ADAPTER.md)
- [Blended sector rotation 回測（20 日 prototype）](docs/research/BLENDED_SECTOR_BACKTEST.md)
- [T86 歷史批次下載器](docs/architecture/T86_HISTORY_DOWNLOADER.md)
- [歷史資料覆蓋稽核](docs/research/DATA_COVERAGE_AUDIT.md)
- [資料目錄 Metadata 索引](docs/architecture/DATA_CATALOG.md)
- [FinMind 三大法人 adapter](docs/architecture/FINMIND_ADAPTER.md)
- [Sector rotation walk-forward / OOS](docs/research/SECTOR_WALKFORWARD.md)
- [Sector rotation 12% 停損 / 移動停損](docs/research/SECTOR_STOPS.md)
- [賣出 / 轉倉 / 空方評估](docs/research/EXIT_AND_SHORT_EVAL.md)
- [2015–2022 熊市 OOS](docs/research/BEAR_OOS_2015_2022.md)
- [整體研究整理與後續方向](docs/research/RESEARCH_SYNTHESIS.md)
- [P0：TAIEX/MTX 與 as-of universe](docs/research/P0_MARKET_UNIVERSE.md)
- [資料流、策略需求與監控架構](docs/architecture/DATA_PLATFORM_ARCHITECTURE.md)
- [Code Review](docs/architecture/CODE_REVIEW.md)
- [AI Agent Skills 缺口分析](docs/architecture/SKILLS_GAP_ANALYSIS.md)
- [TradingView 架構參考](docs/research/STREAM_MONITOR_ARCHITECTURE.md)

### 專案 skills

- `.dsh/skills/tw-futures-quant-research`：回測/WF/OOS/交易歸因/避免過擬合
- `.dsh/skills/tw-futures-data-platform`：資料流/品質監控/dashboard/報表
- `.dsh/skills/database-schema-designer`：schema / migration / index
- `.dsh/skills/c4-architecture`：C4 架構圖
- `.dsh/skills/mermaid-diagrams`：flow / sequence / ERD / C4

兩者邏輯相反，日報酬相關性通常較低，適合做組合驗證。

新增策略只要繼承 `Strategy` 並在 `strategy/__init__.py` 註冊：

```python
# src/tw_futures/strategy/my_strategy.py
from ..models import Bar, Position, Signal
from .base import Strategy

class MyStrategy(Strategy):
    name = "my_strategy"

    @classmethod
    def default_params(cls):
        return {"threshold": 0.5}

    def on_bar(self, bar: Bar, position: Position | None = None):
        # 你的邏輯：看到 bar.close / bar.high / bar.low ...
        if position is None and bar.close > 100:
            return Signal(
                symbol=bar.symbol,
                action="buy",
                reason="價格突破 100",
                stop_distance=bar.close * 0.01,   # 1% 停損
                take_profit_distance=bar.close * 0.02,
            )
        return None
```

重點：
- 策略**只產生訊號**，不決定口數、不直接下單。
- `stop_distance` / `take_profit_distance` 會由引擎依**實際成交價**換算成停損/停利價。
- 策略可自己保存跨 bar 狀態（均線、ATR…），但請在 `reset()` 清空。

---

## 交易日誌與稽核

所有決策/委託/成交/損益都寫入 SQLite（預設 `data/journal.sqlite`）：

| 資料表 | 內容 |
|---|---|
| `runs` | 每次執行的 run_id、模式、設定摘要 |
| `decisions` | 策略訊號、風控是否核准、理由 |
| `orders` | 委託（方向、口數、價格、狀態） |
| `fills` | 成交（價格、口數、手續費、稅） |
| `trades` | 每筆來回交易的淨損益 |
| `equity` | 每根 bar 的權益/保證金 |
| `research` | walk-forward / 多策略比較的研究摘要（JSON） |

查詢範例：

```bash
sqlite3 data/journal.sqlite \
  "SELECT symbol, qty, ROUND(pnl), exit_reason FROM trades ORDER BY id DESC LIMIT 10;"
```

這對應先前文件提到的合規需求：**who / what / when / why 可回溯**。
同一份資料也會被 `dashboard` 讀取，可直接在瀏覽器看交易過程。

---

## 監控面板（dashboard）

不用額外套件，內建一個**本機唯讀網頁**，把「交易過程」與「系統訊息」放在同一頁：

```bash
# 先跑一次回測或 replay 產生資料
python -m tw_futures replay --days 2 --status data/status.json
# 啟動面板（--open 會自動開瀏覽器）
python -m tw_futures dashboard --open
```

預設網址：<http://127.0.0.1:8787>

| 區塊 | 內容 |
|---|---|
| 即時狀態 | paper / live / replay 引擎的權益、未實現/已實現、保證金、持倉、最後事件、心跳時間 |
| Run 資訊 | 資料源、策略與參數、標的、風控參數、K 線週期、Shioaji 模擬/正式環境 |
| 指標卡 | 期末權益、總報酬、最大回撤、交易筆數、勝率、獲利因子、成本 |
| 研究結果 | walk-forward 每窗參數/績效、參數穩定度；多策略比較的相關性矩陣與組合 |
| 權益 / 回撤圖 | 原生 Canvas 繪製，不依賴外部 CDN |
| 交易明細 | 每筆進出場、口數、價格、淨損益、出場原因 |
| 策略決策 | 每個訊號與風控「核准 / 否決」的原因 |
| 委託 / 成交 | orders 與 fills |
| 錯誤告警 | 引擎累計錯誤次數與最後錯誤（紅色橫幅） |
| 系統訊息 | 最新的 `logs/tw_futures_*.log` |

資料來源：

- 歷史：SQLite `data/journal.sqlite`（runs / decisions / orders / fills / trades / equity）
- 即時：`data/status.json` 心跳（paper / live / replay 在每根 K 棒、每次成交、每 30 秒都會更新）
- 訊息：`logs/tw_futures_*.log`

安全設計：

- 面板**唯讀**，沒有任何下單 / 改單 / 平倉 API。
- 預設只綁 `127.0.0.1`，沒有登入機制；若 `--host` 不是本機，必須加 `--allow-remote` 才會啟動。
- 若要在別台裝置查看，請用 **SSH tunnel 或 VPN**，不要把 port 開到公網。
- 緊急停止仍然是 `touch KILL_SWITCH`，不是從面板操作。

可選參數：`--host`、`--port`、`--db`、`--status`、`--logs`、`--allow-remote`（非本機綁定需明確開啟）。

---

## Telegram 通知（選用）

在 `.env` 加上：

```ini
TELEGRAM_BOT_TOKEN=...
TELEGRAM_CHAT_ID=...
```

啟動、成交、風控觸發、平倉、緊急停止都會發訊息。
若不想用，`--no-notify` 或不要設定環境變數即可。

---

## Kill Switch（緊急停止）

在 **專案根目錄** 建立一個空檔案：

```bash
touch KILL_SWITCH
```

引擎在下一個 tick 會：
1. 市價平掉所有部位
2. 停止交易並結束
3. 發 Telegram 通知（若有設定）

危機處理後記得刪除 `KILL_SWITCH`，否則下次啟動會立刻停止。

---

## 台股期貨規格備忘（2026-10 查證）

| 項目 | 內容 |
|---|---|
| 契約單位 | 股票期貨 2,000 股／小型股票期貨 100 股／ETF 期貨 10,000 受益單位 |
| 交割月份 | 當月＋次月＋接下來 3 個季月（3/6/9/12），共 5 期 |
| 最後交易日 | 該月第三個星期三，現金交割 |
| 一般交易時段 | 08:45–13:45；最後交易日只到 13:30 |
| 夜盤 | 17:25–次日 05:00，但目前只有 6 檔股票期貨適用（CDF/QFF、CCF、NYF/SRF、RZF） |
| 漲跌停 | ±10%（以「前一一般交易時段每日結算價」為基準） |
| 最小升降單位 | <10: 0.01；10–50: 0.05；50–100: 0.1；100–500: 0.5；500–2,500: 1；≥2,500: 5（ETF 另訂） |
| 原始保證金 | 依級距 13.5% / 16.2% / 20.25%（另有加高級距） |
| 維持保證金 | 約為原始 × 0.7667（結算:維持:原始 = 1 : 1.035 : 1.35） |
| 期貨交易稅 | 契約金額 × 0.00002，買賣雙方各課一次 |

> 規格會不定期調整。本專案把保證金比率、手續費、稅率、tick 全部參數化，
> 但**實盤前仍請以[期交所公告](https://www.taifex.com.tw/cht/2/sTF)為準**。

---

## 實盤上線檢查清單

上線前請逐項打勾（可參考 `docs/ARCHITECTURE.md` 的路線圖）：

- [ ] 已開期貨戶，並完成 API 約定書簽署
- [ ] `python -m tw_futures doctor` 全綠
- [ ] `python -m tw_futures contracts` 契約解析正確（商品代碼、乘數、到期日）
- [ ] 已在 Shioaji **模擬環境**成功送出並成交至少 10 筆單
- [ ] 已跑 `paper` 模式至少 4 週，且日誌沒有異常
- [ ] 回測已包含手續費、稅、滑價，並做過參數敏感度分析
- [ ] 單日虧損上限、單筆口數、保證金上限已依實際資金調整
- [ ] Kill Switch 演練過（建立 `KILL_SWITCH` → 確認平倉）
- [ ] 斷線/重連/重啟流程演練過
- [ ] Telegram 通知正常
- [ ] 實盤第一週只做 1 口，且每天收盤後對帳
- [ ] 任何一週虧損 > 保證金 10% → 立刻停機回模擬

---

## 已知限制（v1）

- 只支援**日盤**；台積電期貨雖有夜盤，但本專案尚未實作跨午夜時段（列為 Phase 2）
- 實盤/模擬引擎一次只跑**一個策略**；多策略目前只做離線 WF 比較，尚未做即時多策略資金分配
- 單一商品一次一個部位，沒有金字塔加碼
- 回測沒有處理**除權息契約調整**（會影響長期回測正確性）
- 合成行情只跳過週末，沒有台灣國定假日
- 沒有自動換月 roll（目前是到期前平倉，不會自動轉到下個月）
- `replay` 的買賣價是模擬值（收盤價 ± 半 tick），不可用來評估策略優劣
- Shioaji 部分成交（PartFilled）目前視為已成交該數量，未處理剩餘量的改單
- Walk-forward 只能降低（不能消除）過擬合；OOS 也可能只是運氣好，請搭配多窗口、參數穩定度與成本敏感度一起看
- 參數優化只做網格搜尋（沒有貝氏優化/遺傳演算法）
- 多策略組合只做固定權重（等權或指定），沒有動態再平衡/風險平價

---

## 後續路線圖

| 階段 | 內容 | 止損點 |
|---|---|---|
| **Phase 1（本 repo）** | 單機骨架、風控、回測、模擬盤、日誌 | shioaji 串不起來 → 停在基礎 |
| Phase 2 | 夜盤、自動換月、參數優化、3–5 個策略（已內建 2 個；walk-forward 基礎版完成） | 扣成本後全部不賺 → 重新思考策略 |
| Phase 3 | XGBoost 方向過濾器（AI 只當濾網，不當決策者） | ML 無樣本外增量 → 回純規則 |
| Phase 4 | 極小資金實盤、監控儀表板、週/月績效報告 | 一週虧損 > 保證金 10% → 回模擬 |

詳見 [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md)。

---

## 開發與測試

```bash
source ../.venv/bin/activate
pytest -q                      # 202 項測試
python -m tw_futures backtest --days 20
```

新增資料源：繼承 `data.base.DataFeed` 實作 `load(spec, start, end)`，
回傳 index 為 tz-aware `Asia/Taipei`、columns 為 `open/high/low/close/volume` 的 DataFrame。

---

## 參考資料

- 台期所股票期貨契約規格：<https://www.taifex.com.tw/cht/2/sTF>
- 台期所保證金一覽表：<https://www.taifex.com.tw/cht/5/stockMargining>
- Shioaji 官方文件：<https://sinotrade.github.io/>
- Shioaji GitHub：<https://github.com/Sinotrade/Shioaji>
- 先前研究文件（本機）：
  - `~/.openclaw/workspace/trading-system/AI代理自動交易系統_實現構架參考Ａ_gemini-2.5-pro.md`
  - `~/.openclaw/workspace/trading-system/AI代理自動交易系統_實作條件與流程評估_GLM-5.1.md`

---

## 版本紀錄

| 版本 | 日期 | 內容 |
|---|---|---|
| v0.1.0 | 2026-10-24 | Phase 1：資料層、券商層、策略、風控、回測、paper/live、SQLite、Telegram、Kill Switch、測試 |
| v0.2.0 | 2026-10-24 | 新增離線 replay（無帳號驗證 live 引擎）與 Walk-forward 分析（IS→OOS、參數穩定度、WFE） |
| v0.3.0 | 2026-10-24 | 新增布林均值回歸策略與多策略 WF 比較（相關性矩陣、等權組合） |
| v0.4.0 | 2026-10-24 | 新增本機唯讀監控面板（dashboard）與 paper/live/replay 即時狀態心跳（status.json） |
| v0.5.0 | 2026-10-30 | Dashboard P0：WF/compare 寫入 journal、Run 資訊面板、研究結果面板、錯誤告警、非本機綁定保護 |
| v0.6.0 | 2026-11-12 | Shioaji 真實資料接入、唯讀 probe、PBD-inspired 策略（Volume Profile + 15 分方框）、backtest `--strategy/--interval/--symbols` |
| v0.7.0 | 2026-11-12 | Market Profile 80% 規則策略、多標的 PBD 組合設定、backtest `--risk-pct` |
| v0.8.0 | 2026-11-13 | Phase 0 交易歸因工具（時段/趨勢/MAE-MFE/停損分析）、`attribution` CLI |
| v0.9.0 | 2026-11-13 | Phase 1 停損模式 × RR 網格、`StopOverlayStrategy`、`--stop-mode/--stop-atr/--rr` |
| v0.9.1 | 2026-11-13 | Phase 2A 進場 × 停損 × RR 甜蜜點路徑模擬（`scripts/phase2_rr_sweetspot.py`） |
| v0.10.0 | 2026-11-13 | 台指期 MTX 支援、ORB 與區間反轉策略、Phase 2B IS/OOS 實測 |
| v0.11.0 | 2026-11-13 | P1：資料品質、日報 + reports 表、dashboard 品質/日報面板、runner 鎖與重試 |
| v0.12.0 | 2026-11-13 | 自動 Quality Gate：CSV 回測/啟動前檢查，低於門檻拒絕；`--no-quality-gate` 可略過 |
| v0.13.0 | 2026-11-13 | 即時串流品質監控：tick/bar stale、gap/duplicate/out-of-order、status.json quality、dashboard badge |
| v0.14.0 | 2026-11-13 | 架構 review：策略資料需求/資料源能力 registry、資料流分層與解耦設計、code review 文件 |
| v0.14.1 | 2026-11-13 | Git baseline + GitHub Actions CI；修正 quality critical 時仍允許策略出場 |
| v0.14.2 | 2026-11-13 | 新增 project-local skills（quant research / data platform）與 AI Agent skills 缺口分析 |
| v0.14.3 | 2026-11-13 | 安裝 database-schema-designer / c4-architecture / mermaid-diagrams（MIT） |
| v0.14.4 | 2026-11-13 | C4 架構圖：Context / 現況 Containers / 回測與 live 動態 / 目標 Containers |
| v0.15.0 | 2026-11-13 | FeatureStore / MarketView 第一版（ATR）：backtest/live 整合、ma_cross 改用 shared ATR |
| v0.16.0 | 2026-11-13 | FeatureStore 第二個 provider：Bollinger；mean_reversion 改用 shared ATR + Bollinger |
| v0.17.0 | 2026-11-13 | FeatureFreshness：feature 狀態/暖機/stale/error、status.json、dashboard |
| v0.18.0 | 2026-11-13 | PriorDayVAProvider；market_profile_80 改用 shared 前日 VAH/VAL/POC |
| v0.19.0 | 2026-11-13 | WeeklyVPProvider；pbd_inspired 週線過濾改用 shared 前一週 VP |
| v0.20.0 | 2026-11-13 | OpeningRangeProvider；ORB / range_reversal 改用 shared opening range |
| v0.21.0 | 2026-11-13 | RSI / KD / MACD providers（特徵層；尚未接策略） |
| v0.22.0 | 2026-11-13 | RSI/KD/MACD baseline 策略（reversion/momentum）；全期回測皆為負 |
| v0.23.0 | 2026-11-13 | ExecutionKernel：backtest/live 共用 entry/close/risk/broker/journal |
| v0.24.0 | 2026-11-13 | SnapshotRepository / MonitorSnapshotBuilder；dashboard 不再直接查 SQLite |
| v0.24.1 | 2026-11-13 | 新增 Shioaji 使用稽核；標記 live 前高風險項目與 simulation smoke test |
| v0.25.0 | 2026-11-13 | H1/H2 修正（order callback、account reconcile、PartFilled policy）＋ Shioaji 資料盤點 |
| v0.26.0 | 2026-11-13 | OrderBook 5 檔深度、AccountSnapshot margin/position、status/dashboard 顯示 |
| v0.27.0 | 2026-11-13 | AccountSnapshot 風控 gate + 每 60 秒 positions/order health 對帳 |
| v0.27.1 | 2026-11-13 | 新增 Shioaji simulation smoke test 腳本（預設 dry-run） |
| v0.28.0 | 2026-11-13 | fixed_margin sizing 模式 + 7 策略 risk/fixed 回測比較 |
| v0.29.0 | 2026-11-13 | 日線多標的 research harness（cross-sectional momentum / long-short / robustness） |
| v0.30.0 | 2026-11-13 | 板塊熱力、龍頭名單、sector rotation selection policy |
| v0.31.0 | 2026-11-13 | Phase 0 資料下載/覆蓋率；Phase 1 intel 決策包（不含新聞、不下單） |
| v0.32.0 | 2026-11-14 | TWSE 類股指數 + T86 三大法人 adapter / CSV |
| v0.33.0 | 2026-11-14 | SectorHeat flow_mode（price_volume / institutional / blended） |
| v0.34.0 | 2026-11-14 | 20 日 T86 補滿；blended sector rotation 回測 prototype |
| v0.35.0 | 2026-11-14 | T86 歷史批次下載器（續傳、標準化、sector flows） |
| v0.36.0 | 2026-11-14 | T86 WAF 偵測/停止、1 年 partial backtest |
| v0.37.0 | 2026-11-15 | 資料覆蓋稽核：T86 124/930、bars 板塊覆蓋 |
| v0.38.0 | 2026-11-15 | 資料目錄 metadata 索引（OpenAPI + 本地，FTS 搜尋） |
| v0.39.0 | 2026-11-15 | 官方 holidaySchedule adapter；catalog examples |
| v0.40.0 | 2026-11-15 | FinMind 33 檔 932 天歷史；T86 overlap 完全一致；完整 blended 回測 |
| v0.41.0 | 2026-11-15 | FinMind 日線價格、weekly rebalance、next-open 回測、熊市 window |
| v0.42.0 | 2026-11-15 | Sector rotation walk-forward / OOS；結果不穩定、無 alpha |
| v0.43.0 | 2026-11-15 | Sector rotation 12% 固定/移動停損 overlay |
| v0.44.0 | 2026-11-15 | 停損版 walk-forward、max hold、空方先導評估 |
| v0.45.0 | 2026-11-15 | 2018/2020/2022 熊市 OOS；熊市保護不穩定 |
| v0.46.0 | 2026-11-15 | 整體研究 synthesis、牛熊策略差異、停利方向 |
| v0.47.0 | 2026-11-15 | TAIEX/MTX 歷史、143 次 roll、as-of universe 覆蓋 |
| v0.48.0 | 2026-11-15 | 股票期貨 availability filter；2020 熊市由 -10.7% 轉 +3.5% |
| v0.49.0 | 2026-11-15 | 近似 as-of universe：272 檔期貨候選、歷史成交金額龍頭、selection bias 量化 |
| v0.50.0 | 2026-11-15 | as-of 龍頭法人流；price-only 優於 blended，法人流無增量 alpha |
| v0.51.0 | 2026-11-15 | 確認 re-entry 必要性：2020 需 5 日、牛市需 20 日 |
| v0.52.0 | 2026-11-15 | Event-driven regime re-entry 原型：2020 改善，2022 轉差 |
| v0.53.0 | 2026-11-15 | 每日出場 + fast window；每日出場有效，5 日重選龍頭失敗 |
| v0.54.0 | 2026-11-15 | 每日出場 + 隔日 re-entry：+87.5%；fast window 仍否決 |
| v0.55.0 | 2026-11-15 | Regime 設計：SMA100 + 均線斜率，+78.0%、MDD -24.9% |
| v0.56.0 | 2026-11-15 | TAIEX + MTX 雙確認；TAIEX 單獨優於 AND |
| v0.57.0 | 2026-11-15 | 2024–2026 OOS：dynamic re-entry 失效，固定 20 日 +30.4% |
| v0.58.0 | 2026-11-15 | Recovery 50% 部位：2015–22 +93.7%、2024–26 OOS +42.8% |
| v0.59.0 | 2026-11-15 | 2015–2026 全期驗證：+214.8%，但大幅落後 TAIEX |
| v0.60.0 | 2026-11-15 | Trade Ledger：逐筆 BUY/SELL、持有天數、損益 |
| v0.61.0 | 2026-11-15 | TAIFEX 官方期貨下載、2024 實際期貨連續合約 |
| v0.62.0 | 2026-11-15 | 2015–2026 全市場期貨下載；166 檔 continuous，覆蓋仍不完整 |
| v0.63.0 | 2026-11-15 | 245 檔 mapping、流動性 as-of universe、期貨策略方向 |
| v0.64.0 | 2026-11-15 | MTX 日線趨勢 baseline；單一市場趨勢未打敗 buy-and-hold |
| v0.65.0 | 2026-11-15 | Multi-lookback ensemble；OOS Sharpe 1.7、MDD -10% |
| v0.66.0 | 2026-11-15 | Walk-forward + PBO 29.9% + DSR 0.99997 |
| v0.67.0 | 2026-11-15 | Roll-adjusted ensemble；PBO 18.8%、OOS Sharpe 1.66 |
| v0.68.0 | 2026-11-15 | 第二市場驗證：TX/MTX 通過 PBO；TE 高報酬但 PBO 43.8% |
| v0.69.0 | 2026-11-15 | 多市場 TX+TF+XIF+GTF 組合；Sharpe 2.0、OOS 1.9 |
| v0.70.0 | 2026-11-15 | 組合 PBO 10.7%、DSR≈1、OOS Sharpe 2.17 |
| v0.71.0 | 2026-11-15 | 實際成本模型；1,000,000 元無法執行多市場契約 |
| v0.72.0 | 2026-11-16 | TMF 小資金 paper；1 口、權重誤差 +11.47pp |
| v0.73.0 | 2026-11-16 | 每日 paper 記錄腳本；策略研究 agent 工作說明 |
| v0.74.0 | 2026-11-16 | 研究 agent Phase 0 四面向研究計畫 |
| v0.75.0 | 2026-11-16 | Research OS：Director/Executor/Reviewer/Curator + 知識圖譜 |
| v0.76.0 | 2026-11-16 | 第一輪 B1/B2 lookback：B1 NO-GO、B2 NEEDS-MORE |
| v0.77.0 | 2026-11-16 | 專案營運模型、agent 覆蓋與缺漏盤點 |
| v0.78.0 | 2026-11-16 | Data Steward + Ops Monitor；每日資料/paper 檢查 |
| v0.79.0 | 2026-11-16 | 新增 B6：現貨量能/法人流 confirmation 研究因子 |
| v0.80.0 | 2026-11-16 | B2=42 robustness：NO-GO，TX/TF 依賴 |
| v0.81.0 | 2026-11-16 | A1 inverse-vol 60：NEEDS-MORE，TF 依賴 |
| v0.82.0 | 2026-11-16 | B6 現貨 confirmation：NO-GO，無穩定平原 |
| v0.83.0 | 2026-11-16 | Risk Manager 與獨立 Red Team Reviewer |
| v0.84.0 | 2026-11-16 | C2 ATR 停損：NO-GO，Sharpe/MDD 變差 |
| v0.85.0 | 2026-11-16 | D1 Donchian exit：exit5 候選，NEEDS-MORE |
| v0.86.0 | 2026-11-16 | D1 exit5 PBO 0%、DSR≈1；CONDITIONAL |
| v0.87.0 | 2026-11-16 | 資本 2M、風險上限、3 個月 paper 計畫 |
| v0.88.0 | 2026-11-16 | Ops Monitor 閾值對齊 Risk Manager |
| v0.89.0 | 2026-11-16 | 新增 18:40 Paper Signal 排程 |
| v0.90.0 | 2026-11-16 | GitHub 與主機移植 runbook、agent 排程清單 |
| v0.91.0 | 2026-11-16 | Canonical 架構 Map、研究索引 |
| v0.92.0 | 2026-11-16 | 架構解耦、第三方審核 gate、GitHub 可重現清單 |
| v0.93.0 | 2026-11-16 | bootstrap/reproduce、data manifest、Makefile、ADR |
| v0.94.0 | 2026-11-16 | Phase 1 canonical data contracts + ports |
| v0.95.0 | 2026-11-16 | Phase 2 config 單一入口 + 跨檔驗證 |
| v0.96.0 | 2026-11-16 | Phase 3 research pipeline 套件化 |
| v0.97.0 | 2026-11-16 | Phase 4 dashboard read model |
| v0.98.0 | 2026-11-16 | Phase 5 paper-only execution boundary |
| v0.99.0 | 2026-11-17 | 量化知識圖譜本體與缺口映射 |
| v1.00.0 | 2026-11-17 | HFT/造市 out of scope；低頻研究定位 |
| v1.01.0 | 2026-11-17 | Carry / roll yield：NO-GO |
| v1.02.0 | 2026-11-17 | CVaR tail-risk overlay：NO-GO |
| v1.03.0 | 2026-11-17 | 研究架構、review gate、研究凍結 |
| v1.04.0 | 2026-11-17 | Model routing policy：V4-Pro 使用時機 |
| v1.05.0 | 2026-11-17 | 啟用 V4-Pro：session 與 subagent 路由 |
| v1.06.0 | 2026-11-17 | 執行失敗與再進出場機制盤點 |
| v1.07.0 | 2026-11-17 | Crash recovery auto-resume + ResumeGuard |
| v1.08.0 | 2026-11-17 | TAIFEX 個股期貨保證金資料層 |
| v1.09.0 | 2026-11-17 | 執行層冪等 + paper fill + 故障注入 |
| v1.10.0 | 2026-11-17 | UNKNOWN 委託接回重啟 resume 流程 |
| v1.11.0 | 2026-11-17 | TAIFEX 資料索引（OpenAPI 135 端點） |
| v1.12.0 | 2026-11-17 | 股票期貨契約調整資料層 |
| v1.13.0 | 2026-11-17 | 結算價/部位限制/費率資料層 |
| v1.14.0 | 2026-11-18 | 費率接回成本模型 |
| v1.15.0 | 2026-11-18 | 部位限制接回 Risk Manager |
| v1.16.0 | 2026-11-18 | 結算價接回換月/對帳 |
| v1.17.0 | 2026-11-18 | 契約調整後向調整（continuous_adj） |
| v1.18.0 | 2026-11-18 | gap 驗證 + baseline 重測與 live 風險 |
| v1.19.0 | 2026-11-18 | 對照文件四層面 + 驗證 gate |
| v1.20.0 | 2026-11-18 | 蒙地卡羅 bootstrap + 壓力測試 |
| v1.21.0 | 2026-11-18 | Implementation Shortfall 量測框架 |
| v1.22.0 | 2026-11-18 | 常規驗證 Gate（make validate） |
| v1.23.0 | 2026-11-18 | 策略白話說明 + 槓桿 1.5× 測試 |
| v1.24.0 | 2026-11-18 | 槓桿 1.3× / 1.4× 比較 |
| v1.25.0 | 2026-11-18 | 1.4× 候選版本（非正式） |
| v1.26.0 | 2026-11-18 | Telegram 通知接 Paper Signal / Risk ALERT |
| v1.27.0 | 2026-11-18 | Paper 淨資產（equity）追蹤 |
| v1.28.0 | 2026-11-18 | Paper 未實現損益 + 淨資產 |
| v1.29.0 | 2026-11-18 | Release 腳本（README/版本/tag 對齊） |
| v1.30.0 | 2026-11-18 | 每日盤後自動抓取 + TAIFEX --force |
| v1.31.0 | 2026-11-18 | 2007–2014 歷史下載與危機壓力測試腳本 |
| v1.32.0 | 2026-11-18 | 2007–2014 危機壓力測試結果 |
| v1.33.0 | 2026-11-18 | Red Team 審查 Brief |
| v1.34.0 | 2026-11-18 | 修正全域 1 日 lookahead；baseline 重算 |
| v1.35.0 | 2026-11-18 | 研究可重現性：git commit + 資料 fingerprint |
| v1.36.0 | 2026-11-18 | lookahead 修正複驗記錄 |
| v1.37.0 | 2026-11-18 | 修正後重跑全部實驗 |
| v1.38.0 | 2026-11-18 | B6 binary 深入查證：NO-GO |
| v1.39.0 | 2026-11-18 | 全面更正標註 lookahead 失效結果 |
| v1.40.0 | 2026-11-18 | 波動壓縮突破 proposal（尚未記錄結果） |
| v1.41.0 | 2026-11-18 | S1 波動壓縮突破：NO-GO |
| v1.42.0 | 2026-11-18 | 均值回歸 proposal（尚未記錄結果） |
| v1.43.0 | 2026-11-18 | S2 均值回歸：NO-GO |
| v1.44.0 | 2026-11-18 | H1 Stage2+RS 選股：NO-GO |
| v1.45.0 | 2026-11-18 | H1.1 regime filter：NEEDS-MORE |
| v1.46.0 | 2026-11-18 | H2a VCP 篩選：NEEDS-MORE |
| v1.47.0 | 2026-11-18 | H2b -7% 停損：NO-GO |
| v1.48.0 | 2026-11-18 | VCP 型態篩選研究：無 edge |
| v1.49.0 | 2026-11-18 | VCP 嚴格版：20/40 日 OOS 正向 edge |
| v1.50.0 | 2026-11-18 | VCP 可交易回測：Full MDD 過深，不進 live |
| v1.51.0 | 2026-11-18 | 轉向低成本 beta + 風控基準 |
| v1.52.0 | 2026-11-18 | VCP trade-level R:R 正期望值 |

---

> **再次提醒**：先模擬、再小倉、嚴守停損。市場不會因為你寫了程式就對你客氣。
