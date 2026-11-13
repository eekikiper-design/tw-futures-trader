---
name: tw-futures-data-platform
description: "本專案資料流、品質監控、資料需求 registry、dashboard/report 的維運與擴充。Use when: 資料源、tick/bar、quality gate、stream monitor、status.json、dashboard、日報、資料品質、DataHub、FeatureStore、架構解耦。"
whenToUse: "要新增資料源/指標、調整品質門檻、改 dashboard/status、排查 stale/gap、或重構 data/engine 邊界時。"
---
# TW Futures Data Platform

## 分層

```text
Sources → MarketDataHub → TimeframeService → FeatureStore → MarketView
                                              ↘ QualityMonitor → MonitorSnapshot
ExecutionKernel → status.json / dashboard / daily report
```

規則：
- streaming 不計算指標
- 指標不碰 UI / strategy
- 策略只讀 MarketView，不直接抓 feed/DB
- dashboard 只讀 snapshot/API，不直接 SQL

## 資料需求

`src/tw_futures/data/requirements.py` 是 declarative registry：

- `DataKind`：bars / ticks / quotes / depth / volume / underlying_bars / cross_asset / contract_meta
- `Feature`：atr / rsi / kd / macd / vwap / volume_profile / market_profile / opening_range / regime / basis / footprint / order_flow / ml_*
- `StrategySpec`：name / family / direction / requirement / implemented
- `CAPABILITIES`：csv / synthetic / replay / shioaji 各支援什麼

新增策略時：
1. 在 `IMPLEMENTED_SPECS` 或 `RESEARCH_SPECS` 加 spec
2. 若需要新 feature，先確認資料源有對應 data kind
3. 不要假設 tick/depth 一定存在

## 品質 gate

```bash
python -m tw_futures quality --symbol 2330 --gate --min-score 70
python -m tw_futures backtest --source csv --start ... --end ...
python -m tw_futures backtest --source csv --no-quality-gate   # 僅明確例外
```

- `config/config.yaml`：`data.quality_gate`、`data.quality_min_score`
- paper/live 啟動前會檢查 `data/bars/{symbol}.csv` 快取
- 2330 分數可能因「無成交分鐘」偏低；不要直接當資料錯誤

## 即時串流品質

`LiveEngine` 內建 `StreamQualityMonitor`：

- tick age / bar age
- gap / duplicate / out-of-order / invalid OHLC
- status：`ok` / `degraded` / `stale` / `missing` / `closed` / `critical`
- `critical` 只阻擋新進場；既有部位仍可停損/停利/策略 exit
- 寫入 `status.json` 的 `quality` 區塊

設定：

```yaml
data:
  stream_tick_stale_sec: 15
  stream_bar_stale_intervals: 2.5
  stream_halt_after_sec: 30
  stream_max_gaps: 3
  stream_max_duplicates: 1
```

## Dashboard / 日報

```bash
python -m tw_futures dashboard --open
python -m tw_futures report --date 2026-11-13
```

- `/api/status`、`/api/quality`、`/api/reports`、`/api/report`
- dashboard 唯讀、預設只綁 127.0.0.1
- 不要把 port 對外開放

## 新增資料源/指標的順序

1. 在 `CAPABILITIES` 宣告能力
2. 加 data adapter（normalize 成標準 bars/ticks）
3. 加 `FeatureProvider`
4. 寫資料品質檢查
5. 補 tests（正常 + stale/gap/invalid）
6. 才接策略

## 已知限制

- 尚未自動 backfill 重連缺口
- Shioaji 沒有交易所 sequence number
- 缺少完整 order book depth
- no-trade 分鐘會讓 quality 分數偏低

## 驗證

```bash
pytest
python -m tw_futures quality --symbol MTX --gate
```
