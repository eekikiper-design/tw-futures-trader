# C4 Dynamic — 回測流程

```mermaid
C4Dynamic
  title 動態圖 - 回測流程

  Person(trader, "個人交易者", "執行回測")
  Container(cli, "CLI", "Python", "解析參數")
  Container(config, "Config", "YAML", "載入設定")
  ContainerDb(bars, "CSV 1 分 K", "Filesystem", "data/bars/*.csv")
  Container(bt, "Backtest Engine", "Python", "事件驅動回測")
  Container(strategies, "Strategy Registry", "Python", "策略實作")
  Container(risk, "Risk Manager", "Python", "風控")
  Container(broker, "PaperBroker", "Python", "模擬撮合")
  ContainerDb(journal, "Trade Journal", "SQLite", "runs/trades/equity")

  Rel(trader, cli, "1. 執行 backtest")
  Rel(cli, config, "2. 載入 YAML")
  Rel(cli, bt, "3. 啟動")
  Rel(bt, bars, "4. 讀取 bars", "pandas")
  Rel(bt, strategies, "5. on_bar")
  Rel(bt, risk, "6. 核准/口數")
  Rel(bt, broker, "7. 成交")
  Rel(broker, journal, "8. 寫入")
  Rel(bt, cli, "9. metrics / 檔案")
```

## 流程重點

- 回測會先過 `quality_gate`（若 source=csv）。
- 策略只產生 signal；口數/停損/停利由 RiskManager 與 Broker 決定。
- 所有結果寫入 journal，並輸出 `reports/backtest_*`。
