# C4 Dynamic — Paper / Live 流程

```mermaid
C4Dynamic
  title 動態圖 - Paper / Live 啟動與資料流

  Person(trader, "個人交易者", "啟動 paper/live")
  System_Ext(browser, "本機瀏覽器", "看 dashboard")
  System_Ext(shioaji, "Shioaji API", "行情/委託")
  System_Ext(telegram, "Telegram", "通知")
  Container(cli, "CLI", "Python", "paper/live")
  Container(runner, "Runner Lock", "Python", "避免重複啟動")
  Container(agg, "Bar Aggregator", "Python", "tick→bar")
  Container(live, "Live Engine", "Python", "交易 orchestration")
  Container(strategies, "Strategy Registry", "Python", "訊號")
  Container(risk, "Risk Manager", "Python", "風控")
  Container(brokers, "Broker Adapters", "Python", "Paper/Shioaji")
  Container(streamq, "Stream Quality", "Python", "tick/bar 品質")
  ContainerDb(journal, "Journal", "SQLite", "交易日誌")
  ContainerDb(status, "status.json", "Filesystem", "心跳/quality")
  Container(dash, "Dashboard", "Python/HTML", "唯讀 API/UI")

  Rel(trader, cli, "1. 啟動")
  Rel(cli, runner, "2. 取得 lock")
  Rel(live, shioaji, "3. 登入/訂閱")
  Rel(shioaji, agg, "4. tick")
  Rel(agg, live, "5. 完成 bar")
  Rel(live, strategies, "6. on_bar")
  Rel(live, risk, "7. 風控")
  Rel(live, brokers, "8. 送單/平倉")
  Rel(brokers, shioaji, "9. 委託")
  Rel(live, streamq, "10. tick/bar")
  Rel(live, journal, "11. 日誌")
  Rel(live, status, "12. 心跳/quality")
  Rel(live, telegram, "13. 通知")
  Rel(browser, dash, "14. HTTP")
  Rel(dash, status, "15. 讀取")
  Rel(dash, journal, "16. 讀取")
```

## 流程重點

- `RunnerLock` 包住整個 paper/live 生命週期；重複啟動會拒絕。
- quality critical 時**只阻擋新進場**；既有部位的停損/停利與策略 exit 仍可執行。
- dashboard 只讀 `status.json` 與 SQLite，不下單。
