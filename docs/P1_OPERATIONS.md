# P1 維運功能

> 版本：0.11.0 ｜ 日期：2026-11-13
> 目標：把交易系統本體做穩：資料可信、事後可查、啟動不重複。

---

## 0. 自動 Quality Gate

`config/config.yaml`：

```yaml
data:
  quality_gate: true
  quality_min_score: 70
```

- `backtest --source csv`：自動檢查每個標的 CSV；低於門檻直接拒絕。
- `paper` / `live`：啟動前檢查 `data/bars/{symbol}.csv` 快取；沒有快取則跳過（即時串流品質監控是下一步）。
- `--no-quality-gate` 可明確略過；`--quality-min-score` 可覆寫門檻。
- `quality --gate` 可直接在 CI/排程中 exit 1。

```bash
python -m tw_futures backtest --source csv --start 2026-01-01 --end 2026-06-30
python -m tw_futures backtest --source csv --no-quality-gate   # 明確略過
python -m tw_futures quality --symbol 2330 --gate --min-score 70
```

## 1. 資料品質

```bash
python -m tw_futures quality --symbol 2330 --start 2023-01-03 --end 2026-11-12
python -m tw_futures quality --symbol MTX --path data/bars/MTX.csv
```

檢查：
- 缺 bar / 日內斷層
- 重複 timestamp
- 無效 OHLC
- 零成交量
- 最後資料時間

輸出：
- 主控台摘要 + warnings
- 寫入 journal `data_quality` 表
- dashboard「資料品質」面板（最近 20 筆）

分數是 heuristic：
- 90+：良好
- 70–89：可用，但需看 warnings
- < 70：先不要拿來回測/交易

> 注意：股票期貨/台指期沒有成交的分鐘不會有 bar；「缺 bar」不一定是資料錯誤，需搭配 warnings 與交易日誌判讀。

---

## 2. 日報

```bash
python -m tw_futures report --date 2026-11-13
python -m tw_futures report --date 2026-10-30 --journal data/journal.sqlite
```

輸出：
- `reports/daily/YYYY-MM-DD.md`
- journal `reports` 表
- dashboard「交易日報」面板

內容：
- 當日摘要（交易數、淨損益、勝率）
- 執行紀錄（run_id / 模式 / 交易數 / 淨損益 / 期末權益）
- 交易明細
- 最新資料品質

---

## 3. Dashboard

```bash
python -m tw_futures dashboard --open
```

既有：
- 即時狀態、Run 資訊、權益/回撤、交易/決策/委託/成交、研究結果、系統訊息

新增：
- 資料品質（分數/缺 bar/重複/斷層/warnings）
- 交易日報（選日期，直接看 Markdown 內容）

新增 API：
- `GET /api/quality`
- `GET /api/reports`
- `GET /api/report?id=...`

仍為唯讀、預設只綁 127.0.0.1。

---

## 4. Runner

```bash
# 先確認鎖與設定，不啟動交易
python -m tw_futures runner --mode paper --dry-run

# 啟動 paper（含鎖、預設重試 3 次）
python -m tw_futures runner --mode paper --retry 3 --duration 3600

# 直接跑 paper/live 也會自動取得鎖
python -m tw_futures paper --duration 3600
python -m tw_futures live --confirm-live
```

機制：
- `data/runner.lock`：PID + 模式 + 開始時間
- 同一時間只能有一個 paper/live
- 舊鎖若 PID 已死會自動清除
- 啟動失敗可重試（指數退避）
- `paper`/`live` 都有 `--lock-file`、`--no-lock`、`--retry`

> 正式環境仍受 `config.shioaji.production`、`--confirm-live`、`ENABLE_LIVE_TRADING=true` 三道開關保護。

---

## 5. 即時串流品質監控

架構參考：[`STREAM_MONITOR_ARCHITECTURE.md`](research/STREAM_MONITOR_ARCHITECTURE.md)

`LiveEngine` 會持續檢查每個標的：

- 最後 tick 時間 / tick age
- 最後 bar 時間 / bar age
- 缺 bar、重複 bar、亂序、無效 OHLC
- 交易時段外標記 `closed`，不誤判 stale

設定（`config.yaml`）：

```yaml
data:
  stream_tick_stale_sec: 15
  stream_bar_stale_intervals: 2.5
  stream_halt_after_sec: 30
  stream_max_gaps: 3
  stream_max_duplicates: 1
```

狀態：
- `ok` / `degraded` / `stale` / `missing` / `closed` / `critical`
- `critical` 時**禁止新進場**，既有部位的停損/停利仍運作
- 寫入 `status.json` 的 `quality` 區塊；dashboard 狀態列會顯示品質 badge
- 不 forward-fill、不把 stale 價格當新價格

## 6. 每日/每週檢查清單

每日開盤前：
- [ ] `quality` 分數 > 70（或確認 warnings 可接受）
- [ ] `doctor` 通過
- [ ] `status.json` 新鮮
- [ ] 沒有殘留 `runner.lock`

收盤後：
- [ ] 產生 `report`
- [ ] 檢查 dashboard 交易/決策/錯誤
- [ ] 確認 equity 與券商一致

每週：
- [ ] 檢查資料品質趨勢
- [ ] 檢查 log rotation / 磁碟
- [ ] 回顧策略與風控事件

---

## 7. 尚未完成（P1 後續）

1. 自動 quality gate（低於門檻拒絕回測/paper）
2. 日報靜態 HTML 匯出
3. dashboard 多 run 疊圖、價格/持倉圖、log 篩選
4. runner 排程（launchd/cron）與 Telegram 告警整合
