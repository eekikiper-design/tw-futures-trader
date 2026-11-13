# 即時行情監控架構參考（TradingView 等）

> 日期：2026-11-13 ｜ 目的：設計本專案的 streaming quality monitor

---

## 1. TradingView 的資料架構（公開資料）

### 1.1 歷史與即時分離

TradingView 的 Charting Library **本身不含行情資料**；它透過 Datafeed API 向你的後端拿：

- `getBars`：歷史 K 線（REST）
- `subscribeBars` / `unsubscribeBars`：即時更新（WebSocket）
- `onRealtimeCallback`：把新 bar/更新 bar 推回圖表
- `onResetCacheNeededCallback`：重連後要求圖表清 cache，重新拉歷史補缺口

參考：
- [Datafeed API](https://www.tradingview.com/charting-library-docs/latest/connecting_data/datafeed-api.md)
- [Streaming implementation tutorial](https://www.tradingview.com/charting-library-docs/latest/tutorials/tutorials/implement_datafeed_tutorial/Streaming-Implementation.md)

### 1.2 單一共享連線 + 多訂閱

TradingView 官方教學明確建議：

- **一個 WebSocket** 共享給所有 chart/symbol/resolution，而不是每個圖表一條連線。
- 用 ref-count 管理訂閱：第一個訂閱才送 SUBSCRIBE，最後一個取消才送 UNSUBSCRIBE。
- 斷線後指數退避重連、重新訂閱所有 stream。
- 重連後呼叫 `onResetCacheNeededCallback`，讓圖表重新抓歷史，補上斷線期間的缺口。

### 1.3 串流只送即時資料

TradingView 對 broker 的 streaming 規範：

- `/streaming` 只送 **real-time data**，不送 snapshot。
- 連線中斷要立刻重連；TradingView 最多建立 4 條同時連線，期待每條拿到相同資料。
- 延遲必須 < 1 秒。
- 歷史/快照由另一個 API 提供，不混在串流裡。

參考：
- [Broker streaming 規範](https://ar.tradingview.com/broker-api-docs/data/streaming/)

### 1.4 批次更新，不要每個 tick 重畫

官方教學用 250ms 批次 flush：tick 進來只更新 in-flight bar，固定時間才呼叫 `onRealtimeCallback`，避免每個 tick 重畫。

### 1.5 基礎設施

TradingView 的 backend 職缺列出 Erlang / Golang / Kubernetes / Elasticsearch，屬於高併發 WebSocket 與分散式服務；這不是我們單機系統需要複製的規模。

參考：
- [TradingView Senior Backend Developer](https://jobs.techstars.com/companies/tradingview/jobs/65068699-senior-backend-developer)

---

## 2. 市場資料品質的常見原則

| 原則 | 說明 |
|---|---|
| stale vs missing 分開 | 「曾經有資料但太舊」和「從來沒資料」是不同狀態 |
| 時間戳對齊 | 用 exchange timestamp，不用本機收到時間假裝是市場時間 |
| gap / sequence | 交易所 feed 有 sequence number；缺失要能偵測與補齊 |
| 重連後 reset | 斷線期間的資料不能只靠即時流補，必須重抓歷史 |
| 延遲 SLO | 即時資料延遲超過門檻要告警 |
| 不 forward-fill 假裝有資料 | 凍結價格不能當成新資料 |
| 資料狀態要可觀測 | dashboard/health 要能看到 last update、age、gap、error |

參考：
- [HKEx OMD sequence / line A/B](https://www.hkex.com.hk/eng/prod/dataprod/Documents/HKEx_OMD_Binary_Interface_Specifications_v1_10.pdf)
- [market-data-normalizer：stale vs missing](https://pypi.org/project/market-data-normalizer/1.34.0/)
- [NIKSUN：sequence gaps / latency 監控](https://niksun.com/trade.html)

---

## 3. 本專案的對應設計

我們不需要 TradingView 的規模，但可以套用同樣的「資料品質狀態機」：

```text
Shioaji tick
   │
   ▼
BarAggregator ──► LiveEngine ──► Strategy/Risk/Broker
   │
   ▼
StreamQualityMonitor
   ├─ per-symbol last tick / last bar
   ├─ tick age / bar age
   ├─ gap / duplicate / out-of-order / invalid
   ├─ status: ok / degraded / stale / missing / closed / error
   └─ status.json → dashboard 品質 badge
```

設計原則：

1. **只監控，不偷偷補值**：不 forward-fill、不把 stale 價格當新價格。
2. **狀態分級**：`ok` → `degraded` → `stale` → `critical`；critical 時**禁止新進場**，但既有部位的停損/停利仍運作。
3. **交易時段感知**：收盤後/假日不把「沒有 tick」誤判為 stale。
4. **可觀測**：`status.json` 增加 `quality` 區塊；dashboard 顯示品質 badge 與 per-symbol age。
5. **重連/錯誤事件**：tick 例外、斷線、重連都計入 quality state，並在恢復後自動解除封鎖。
6. **門檻可設定**：tick stale 秒數、bar stale 週期數、gap/duplicate 上限。

---

## 4. 不在這輪做的部分

- 多市場多資料源仲裁（TradingView 等級）
- 交易所 sequence number / 多線冗餘
- WebSocket 重新訂閱（Shioaji SDK 已管理連線）
- 歷史缺口自動 backfill（先標記 stale/degraded，下一步再做）

> 這輪目標：把「即時資料壞掉時，系統知道且不再進場」這件事做對。
