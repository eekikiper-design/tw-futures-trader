# 唯讀同步行情原始採集 v1（TXF／TWN／MTWN）

**狀態：離線實作與合成驗證完成；真實採集尚未接線。** 本次新增程式只做
read-only 採集、存檔、驗證與投影；不登入、不連券商、不下單、不啟動任何
常駐程序、不改排程或現行服務／狀態。所有測試資料皆為合成，不是市場資料。

## 範圍與來源區別

| 商品根 | 交易所 | 採集介面 | raw archive `feed` |
|---|---|---|---|
| TXF | TAIFEX | Shioaji 期貨／選擇權 bid-ask callback（`on_bidask_fop_v1`） | `shioaji` |
| TWN | SMX | 永豐期貨海期 MDC（`libMDCApi` quotation stream） | `spf_mdc` |
| MTWN | SMX | 同上，MDC 商品清單的 `SMX / MTWN`；**不是** TWN，也不是 Shioaji／SorAPI | `spf_mdc` |

- `ROOT_FEED`／`ROOT_EXCHANGE` 在正常化與驗證時強制上述對應；把 MTWN 標成
  Shioaji、SorAPI、SGX 或把 TWN 當 MTWN 都會被拒絕。
- 合約只挑每個商品根**尚未到期的前兩個標準月**。週契約、跨月價差、連續月
  代碼在選約時被忽略，不會被當成單腿或替補月份。任一年月缺少或錯置到期
  資料時整次選約失敗，不會跳過它去選第三個月。到期時間以券商／期交所及
  SGX 正式資料為準；fixture 內的到期日是合成的。
- 真正要採集時，adapter 必須先把 vendor 商品卡正規化為
  `{root, code, exchange, month, expiry}`；不能自己推測到期日。

## 檔案

- `src/tw_futures/monitor/readonly_capture.py`：schema、normalizers、
  `CaptureSession`、archive 驗證、`project_archive`。匯入時不載入
  Shioaji／libMDCApi，也不讀憑證或既有狀態。
- `scripts/capture_spread_quotes.py`：離線 CLI（見下）。
- `tests/fixtures/readonly_capture_synthetic_feed.json`：明標
  `synthetic: true` 的假 callback fixture；TXF 事件用 Shioaji 形狀，TWN／
  MTWN 事件用 MDC 形狀，價格、委託量、到期日、raw clock 整數與斷線事件
  全是虛構。
- `tests/test_readonly_capture.py`：離線測試。

## Raw archive：`tw_futures_readonly_raw/v1`

一個 append-only JSONL；每行都有 `capture_schema`、連續 `seq`（從 1 起）及
`kind`。第一行必為 `header`；writer 用 exclusive-create，已存在的檔案不
覆寫。`header.synthetic` 區分合成 fixture 與未來真實紀錄；`note` 保存
說明。目前的 writer 沒有接手既有 archive 的 resume 功能。

### `feed`：連線狀態

`recv_ts`（主機收到狀態事件的時間，含 UTC offset）、`feed`、`state`
（只允許 `connected`／`disconnected`）。vendor 原始狀態碼可放
`vendor_state`（原樣保留，不自行解讀），`reason` 可選。archive 未出現過
狀態前視為 `unknown`。斷線後不會接受該 feed 的新 quote；已收到的舊 quote
仍留在 archive，但投影時會因 `feed_disconnected` 變成 `depth: null`，不
會把舊簿當成最新。

### `catalog` 與 `selection`

- `catalog`：`recv_ts`、`feed`、`instruments`（正規化後、只含該 feed 的
  標準月契約）。`spf_mdc` 可同時含 `TWN` 與 `MTWN`，兩者各自是獨立 root。
- `selection`：`recv_ts`、`by_root`，每個 root 恰好兩個正在交易月的代碼
  （月份由近到遠）。`basis` 說明選約規則。archive 驗證時確認選到的代碼在
  已記錄的 catalog 有相符 root／feed／月份，且 quote 只能來自當下的 selection。

### `quote`：一次 vendor 報價推送

必要欄位：

| 欄位 | 意義 |
|---|---|
| `recv_ts` | 主機收到這個 callback 的時間（含 offset）；只代表接收 |
| `feed` / `exchange` / `root` / `code` | 來源與確切單月合約；由 normalizer 驗證 |
| `source_ts` | 已解碼的 vendor 時間（含 offset），或 `null`；見下 |
| `source_time_status` | 時間解碼狀態；見下 |
| `source_time_raw` | vendor 原始時間欄位（原樣 JSON 值）或 `null` |
| `levels` | `{"bids": [[price, size], ...], "asks": [...]}`，由最佳到最差排序 |

其他選用欄位：`last`、`volume`（MDC Deal）、`ts_state`、`trading_day`
（MDC Basic）；Shioaji bid-ask 沒有這些值時一律 `null`。`levels` 只保留
價格大於 0、數量為正整數的 vendor 檔位；零價／零量 padding 與不存在的
檔位不補齊、不推測、不平均。一側缺簿或雙側皆空仍會存進 raw archive，但
投影為 `depth: null`（`empty_or_one_sided_book`）。目前 normalizer 對 MDC
最多讀 `BidPrice1..20`／`AskPrice1..20`；實際 adapter 要能從 raw
`MdcsQuotation.Depth` 拿出多少檔就存多少檔。

#### 時間規則（重點）

`recv_ts` 與 `source_ts` 是不同欄位，永不互相取代。

- `source_time_status` ∈ `vendor_aware`（vendor 時間自帶 offset）、
  `adapter_assumed_offset`（vendor 給 naive 時間，adapter 明確宣告 assume
  的 offset）、`adapter_verified_clock`（adapter 用已驗證格式／時區解碼的
  raw clock）、`raw_unparsed`（有原始欄位但未解碼）、`missing`（vendor
  沒給時間）。`source_ts` 為 null 時只可能是後兩種。
- **MDC**：`normalize_mdc_raw` 讀 raw `Depth.Date`／`Depth.Time`（對應
  `PyMdcApiC.py` 的 `MdcsQuoteDepth`），原樣寫入
  `source_time_raw = {"field": "MdcsQuoteDepth.Date/Time", "Date": ..., "Time": ...}`。
  官方 wrapper `PyMdcQuote.MdcQuotation` 目前只收 bids/asks，沒有保留
  `Depth.Date/Time` 或 `Deal.Date/Time`；因此未來 adapter 必須直接讀
  raw struct（或另一個不回退 wrapper），不能只傳 wrapper 的欄位。
  由於整數格式與時區**尚未驗證**，normalizer 不會把它轉成 `source_ts`：
  未提供已驗證解碼結果時為 null（`raw_unparsed`），不會拿 `recv_ts` 補。
  已驗證的解碼器可另外傳 `source_ts`，raw 欄位仍完整保留。
- **Shioaji**：`OnBidAskFOPV1.datetime` 若自帶 offset → `vendor_aware`；
  naive 時間只有在 adapter 明確給 `naive_offset` 時才轉成
  `source_ts`（`adapter_assumed_offset`，raw 原值及 offset 都保留；既有
  monitor 假設 +08:00，但仍應以官方文件確認）。沒有 offset 時
  `source_ts: null`。`simtrade: true` 的模擬報價會被拒絕。
- 原始 `source_time_raw` 是稽核欄位，不是可直接餵給 replay 的時間。

### `observation`：同步觀測點

`recv_ts` 是主機觀察時間；`feeds` 固定列兩個 feed 當下的
`connected`／`disconnected`／`unknown`；`books` 恰好列出目前 selection 的
每個合約，值為該合約最後一筆 quote 的 `seq` 或 `null`。observation 的
`recv_ts` 必須嚴格遞增，且不得早於先前已記錄事件或所引用的 quote。這個
時間只是 frame 的排序／觀察時鐘，**不會**寫成任何一腿的來源時間。

## CLI（只離線）

```powershell
.\.venv\Scripts\python.exe scripts/capture_spread_quotes.py simulate-fixture `
    tests/fixtures/readonly_capture_synthetic_feed.json ..\.tmp\capture.jsonl
.\.venv\Scripts\python.exe scripts/capture_spread_quotes.py validate ..\.tmp\capture.jsonl
.\.venv\Scripts\python.exe scripts/capture_spread_quotes.py project ..\.tmp\capture.jsonl `
    --output ..\.tmp\projection.jsonl
```

`simulate-fixture` 只接受 `fixture_schema = tw_futures_readonly_synthetic_feed/v1`
且 `synthetic: true` 的 fixture，把假 callback 經由正式 normalizers 與
`CaptureSession` 寫成 raw archive（過程不碰網路）。`validate` 嚴格重讀
archive 並印摘要；`project` 只產生下面明定的新投影 schema。CLI 沒有 live
模式；所有輸出路徑都不覆寫既有檔案，失敗時 exit code 2。

## 投影：`tw_futures_readonly_projection/v1`

每筆是「一個 observation 的 frame」：

- `ts` = observation 的 `recv_ts`，`time_basis: "host_receive_observation"`；
  只供排序與判斷當時 feed 狀態，**不是交易所時間**。
- `capture_schema`／`capture_synthetic`／`observation_seq`／`feed_state`；
  `sources` 指明 TXF→`shioaji`/`TAIFEX`、TWN 與 MTWN→`spf_mdc`/`SMX`。
- `legs` 分 `TXF`、`TWN`、`MTWN`，各兩檔（code、month、expiry、feed、
  exchange、quote_seq）。`depth` 為 `null` 或：
  `{source_ts, recv_ts, source_time_status, bids, asks, last, volume, ts_state}`；
  bids／asks 保留完整多檔（不是只留一檔）。`depth_unavailable_reason` 列明
  `no_quote`、`feed_disconnected`、`feed_state_unknown`、
  `quote_before_disconnect`（斷線前的舊 quote；即使 feed 已重新 connected，
  在下一個新 quote 到來前也不得復活）、
  `source_time_unavailable`、`source_time_after_receive`（vendor 時間晚於
  收到它的主機時間）、`source_time_after_observation`、
  `empty_or_one_sided_book` 等。
- `depth: null` 時，原本收到的資料只放在 `last_known_quote`（含 raw
  clock、原 recv/source 時間、完整檔位）；它明確不是可用深度，回放不得
  拿它補值。

### 如何接到「後續三商品多檔回放」

**不是**直接餵給現有 `scripts/replay_spread_liquidity.py`。既有
`liquidity_replay.decode_frame` 只吃舊 L1 frame 的
`txf_source: "taifex_exchange_depth"` 與 MTWN
`source: "sgx_mdc_exchange_depth"`；這份新採集是**vendor 即時推送原始
快照**，尚未證明是交易所歷史深度，也不是舊的歷史檔格式，所以投影不寫這
兩個標籤；測試也確認 `decode_frame(projection_frame)` 會被拒絕。舊 L1
replay 需要的 `bid`／`ask`／`bid_size`／`ask_size` 只是多檔的 top-of-book，
無法承載這次保存的完整檔位。

後續若要新增三商品多檔 replay adapter（本次未改任何 replay 程式），介面
應如下：

1. 對每個 frame 依 `ts` 順序處理；只有 `feed_state[feed] == "connected"` 且
   `depth is not None` 的腿才是候選。`TWN` 與 `MTWN` 分開當兩個不同商品
   根，永不交叉代用；`TXF` 只來自 `shioaji`。不把 `last_known_quote`、
   沒有 `source_ts` 的 quote 或 poll/observation 時間塞進 depth。
2. 每腿深度事件的時間用 `depth.source_ts`（不是 frame `ts`、
   `recv_ts`）；`depth.recv_ts` 可另留作延遲／時鐘偏差稽核。多檔回放可直
   接用 `bids`／`asks` 全部檔位算可成交均價、口數與滑價；若只要 L1，取
   各側第一檔，不要重新命名為舊的交易所歷史來源。
3. 價格新鮮度、兩腿同步、口數與寬度限制由 replay 用 `source_ts` 及自己的
   政策判定；`ts` 僅協助對齊 observation。FX、配對基準、正式共同交易
   行事曆不在這份 capture 範圍，仍需另行提供／核對後才能判讀模擬結果。

## 真實採集尚欠的入口與核准

本次沒有實作任何 live adapter 或常駐 runner，也沒有啟動暫時連線；這不
是「已可上線採集」的宣告。要真的採集，至少尚欠：

1. **核准**：使用者或授權人明確批准唯讀行情採集（不是交易、不是常駐
   服務），及核准的券商行情權限／範圍與執行窗口。不應由本次離線工作自
   行登入或啟用。
2. **Shioaji（TXF）**：有效的 API key／secret（由既有部署環境提供），
   已開通可訂閱期貨 bid-ask 的帳號與商品權限；adapter 需正確序列化
   callback、以 `simtrade=False` 排除模擬 tick、確認 naive datetime 的時
   區假設，並把真實 `code`／`datetime`／五檔 arrays 傳入
   `CaptureSession.shioaji_bidask`。本次未讀任何憑證。
3. **SPF MDC（TWN／MTWN）**：海期行情 API 權限與核發的 host／user／pwd
   （永豐海期 API，不是 Shioaji、不是 SorAPI 下單介面）；x64 Python 與
   `libMDCApi.dll`。adapter 要把 `quotation_change`／`quotation_response`
   callback 的 raw `MdcsQuotation` 傳入 `CaptureSession.mdc_quote`，尤其
   直接讀 raw `Depth.Date`／`Depth.Time`，不能只依賴現有 `PyMdcQuote`
   wrapper（它目前丟掉時間欄位、也只暴露部分檔位）。本次未讀
   `spf-twn/config.json`、憑證或原始券商日誌，也未修改 `spf-twn`。
4. **時間與契約驗證**：MDC `MdcsQuoteDepth.Date/Time` 的整數格式與時區、
   Shioaji naive datetime 的時區、兩市場正式到期時間／最後交易日／交易
   時段行事曆，皆需官方文件或經核准的唯讀抽樣核對；在那之前 MDC depth
   只能停在 `raw_unparsed`，投影為 null，不能視為可回放深度。
5. **執行與歸檔**：有核准的 bounded run 入口（登入、訂閱、輪詢
   observation cadence、斷線偵測、乾淨關閉）與受監控且不覆寫現行服務狀態
   的輸出目錄、容量／輪替方式。目前 `CaptureSession` 只提供同步 API 與
   exclusive-create archive，不處理多執行緒 callback 鎖、重連、resume、
   磁碟滿或長時間運行；這些要另案審查，不能以這個離線模組冒充已具備。
6. **後續 replay**：上述三商品多檔 adapter 與 replay 政策；舊 L1 replay
   不是相容入口，需保留新的來源標示直到另行驗證。

## 驗證

- `pytest tests/test_readonly_capture.py tests/test_liquidity_replay.py tests/test_executable_spread.py -q`
  → 31 passed；`ruff check` 新增的三個檔案全數通過。
- 同一工作樹全套 `pytest` → 413 passed、4 skipped（34.55s）。
- 覆蓋：合成 fixture 至 raw archive 至 projection 的決定性 round trip；
  三 root／近次月分離；多檔深度原樣保留與不補空檔；MDC raw Date/Time
  保留但未解碼時 `source_ts` 為 null；只有 receive time 的 depth 為 null；
  Shioaji naive／aware／simtrade 規則；斷線時 depth 為 null 且舊資料只在
  `last_known_quote`；斷線重連後未有新 quote 前舊簿不得復活；未知／錯接
  feed、錯合約、錯交易所、seq／時序／
  levels 損壞的 archive 被拒；舊 `decode_frame` 拒絕新投影；CLI 不覆寫
  既有輸出。所有資料為假資料，不能證明真實券商時鐘、口數、成交或延遲。
