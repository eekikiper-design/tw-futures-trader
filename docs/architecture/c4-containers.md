# C4 Containers — 現況

> 範圍：目前程式碼的 deployable/runtime building blocks。`data/requirements.py` 的 spec registry 屬於程式庫，不畫成 container。

```mermaid
C4Container
  title 容器圖 - tw-futures-trader（現況）

  Person(trader, "個人交易者", "操作 CLI 與 dashboard")
  System_Ext(shioaji, "永豐 Shioaji API", "行情/帳務/委託")
  System_Ext(telegram, "Telegram Bot API", "通知")
  System_Ext(browser, "本機瀏覽器", "唯讀 UI")

  System_Boundary(tw, "tw-futures-trader（單機）") {
    Container(cli, "CLI", "Python argparse", "backtest/paper/live/walkforward/report/quality")
    Container(config, "Config", "YAML + dataclasses", "symbols、risk、costs、data、execution")
    Container(runner, "Runner Lock", "Python", "避免重複 paper/live")
    Container(feeds, "Data Adapters", "pandas / Shioaji", "CSV / synthetic / replay / Shioaji")
    Container(agg, "Bar Aggregator", "Python", "live tick → N 分 K")
    Container(bt, "Backtest Engine", "Python", "事件驅動回測、成本、績效")
    Container(live, "Live Engine", "Python", "paper/live 執行、風控、心跳")
    Container(strategies, "Strategy Registry", "Python", "6 個已實作策略 + specs")
    Container(risk, "Risk Manager", "Python", "口數、保證金、單日虧損、時段")
    Container(brokers, "Broker Adapters", "Python", "PaperBroker / ShioajiBroker")
    Container(quality, "Quality Gate", "Python", "CSV 歷史資料 preflight")
    Container(streamq, "Stream Quality Monitor", "Python", "tick/bar stale/gap/duplicate")
    Container(report, "Reporting", "Python", "每日 Markdown 報告")
    Container(dash, "Dashboard", "http.server + HTML/JS", "唯讀 status/journal/report")
    ContainerDb(journal, "Trade Journal", "SQLite", "runs/trades/equity/quality/reports")
    ContainerDb(files, "CSV bars / status", "Filesystem", "data/bars、status.json")
  }

  Rel(trader, cli, "執行")
  Rel(trader, browser, "開啟")
  Rel(browser, dash, "HTTP /api", "127.0.0.1")
  Rel(cli, config, "載入")
  Rel(cli, bt, "啟動回測")
  Rel(cli, live, "啟動 paper/live")
  Rel(cli, report, "產生報告")
  Rel(cli, quality, "資料品質檢查")
  Rel(cli, dash, "啟動面板")
  Rel(cli, runner, "取得 lock")

  Rel(bt, feeds, "讀取 bars")
  Rel(bt, strategies, "on_bar 訊號")
  Rel(bt, risk, "風控")
  Rel(bt, brokers, "模擬成交")
  Rel(bt, journal, "寫入 trades/equity")

  Rel(live, shioaji, "登入/訂閱/下單", "HTTPS/WebSocket")
  Rel(shioaji, agg, "tick")
  Rel(agg, live, "完成 bar")
  Rel(live, strategies, "on_bar 訊號")
  Rel(live, risk, "風控")
  Rel(live, brokers, "送單/平倉")
  Rel(brokers, shioaji, "真實/模擬委託")
  Rel(live, streamq, "餵 tick/bar")
  Rel(live, journal, "寫入 decisions/fills/trades")
  Rel(live, files, "status.json")
  Rel(live, telegram, "通知")

  Rel(feeds, files, "讀 CSV / 快取")
  Rel(quality, files, "檢查 CSV")
  Rel(report, journal, "讀 journal / 寫 reports")
  Rel(dash, journal, "讀 runs/trades/quality/reports")
  Rel(dash, files, "讀 status.json")

  UpdateLayoutConfig($c4ShapeInRow="4", $c4BoundaryInRow="1")
```

## 備註

- `BacktestEngine` 與 `LiveEngine` 目前是兩個獨立 container；這正是 Code Review 標記的 duplication 風險。
- `Quality Gate` 只檢查 CSV；`Stream Quality Monitor` 只檢查 live tick/bar。
- `Dashboard` 直接查 SQLite；目標架構會抽 `SnapshotRepository`。
- `Runner Lock` 是一個 process-level lock，不是獨立服務。
