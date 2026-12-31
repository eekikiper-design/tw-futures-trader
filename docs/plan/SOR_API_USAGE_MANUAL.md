# SOR／MDC／Shioaji API 使用手冊（實務版）

> 建立：2026-12-24 ｜ 用途：**換模型、記憶缺失時，照這份就能調用券商 API**。自含式：參數、格式、work_id、程式碼入口、簽章替代都在這裡。
> 原始規格文件：`docs/vendor/`（12 份，對照見 `docs/plan/SOR_SDK_FILES_MAP.md`）。

---

## 0. 三套 API 總覽

| API | 用途 | 認證 | 主機 | 程式碼入口 |
|---|---|---|---|---|
| **Shioaji** | 台指期（TXF）行情＋下單＋保證金 | API key＋secret（`.env` 的 SJ_API_KEY/SEC_KEY） | 203.66.91.31:443 | `src/tw_futures/broker/shioaji.py` |
| **MDC** | 富台指（TWN/MTWN）行情深度 | user/pwd（`spf-twn/config.json`） | 203.66.91.31:443 | `spf-twn/PyMdcApiC.py`、`twn_quote.py`、`mtwn_quote.py` |
| **SOR** | 富台指（海期）下單＋查詢 | user/pwd（同上，與 MDC 共用） | **正式板橋 210.59.255.56:6003**／仁愛 203.66.91.56:6003／測試 218.32.76.112:6003 | `spf-twn/PySorClient.py` |

> 帳密：`spf-twn/config.json`（user/pwd，MDC 與 SOR 共用）。**永不上 git**。

---

## 1. SOR 連線與登入

```python
import PySorClient as sor          # 需 chdir 到 spf-twn（DLL 從 CWD 載入）
client = sor.SorClient()
ok = await client.connect("210.59.255.56:6003", user, pwd)
# 成功後：get_accounts() 回可用帳戶（Accs 表：mkt/bkno/ivac/subac）
```

- 登入結果 `SgnResult` 的 `head`/`mod` 表有 `sgnact` 欄位（簽章模式，永豐=0）。
- 帳戶例：`F002000-2205757-`（bkno=F002000、ivac=2205757、mkt=10＝台期權+外期）。

## 2. SOR 下單（海期）

- **表格**：`REQ:FrfNew`（外期權新單，表格 ID=**4**，msgCode=**0x81**）。
- **19 欄位（依序）**：

| idx | 欄位 | 說明 |
|---|---|---|
| 0-4 | ClOrdID, UsrDef, BrkNo, IvacNo, SubacNo | 委託ID、自訂、券商 F002000、帳號 2205757、子帳（空） |
| 5 | Side | B買/S賣 |
| 6 | Symbol | 券商格式，例 `MTWN.2612` |
| 7 | TIF | R=ROD、F=FOK、I=IOC、C=GTC、D=GTD |
| 8 | PriType | L=限價、M=市價、S=停損 |
| 9-10 | Price, Price2 | 委託價、觸發價 |
| 11 | Qty | 口數 |
| 12 | PosEff | O新倉/C平倉/A自動/D當沖/d開倉當沖/T平今 |
| 13 | SalesNo | 營業員（空） |
| 14-16 | SegMkt, ExchgMkt, ExchgID | 由券商後臺指定（ExchgID=SMX） |
| 17 | GTDateYYYYMMDD | GTD 有效日 |
| **18** | **DigSgn** | **數位簽章（base64 PKCS7，無 \n \r）** |

- **封包格式**（2 行，`\x01` 分隔）：
  ```
  -----{seq}\x01{表格ID}\n
  {ClOrdID}\x01{UsrDef}\x01…{DigSgn}\x01…
  ```
- 下單用 `client.send_order(account_id, "FrfNew", req_fields)`（`PySorClient.py`），簽章由 `PySorCertHandler.py` 處理。
- 回報：`RPT:FrfNew`（40 欄位）經 callback 填 `client.all_orders["FrfOrd"]`；`OrderSt`/`LastMessage` 看結果。

## 3. SOR 查詢（work_id，msgCode=0x80，不需簽章）

```python
client.send_task_request("QBal", [("bkno","F002000"),("ivac","2205757"),("MCODE","NTX")])
# 結果在 client._last_task_result（big5 + \x01 表格；解析器 spf-twn/test_sor_query.py）
```

| work_id | 用途 | 參數 |
|---|---|---|
| **QBal** | 國內權益數 | bkno, ivac, MCODE（NTX=台幣本位/USD=美金本位；單一幣別查詢，多幣別需分次查） |
| **QBalF** | 國外權益數 | bkno, ivac, CURRENCY（ALL 一次回多列：USD/NTD/空 CURRENCY=約當台幣彙整） |
| QINV / QINVF | 國內／國外未平倉餘額 | bkno, ivac |
| QOpnPosF / QYOpnPosF | 國外未平倉明細／昨日部位 | bkno, ivac |
| QHOIF | 國外歷史沖銷 | bkno, ivac, SDATE, EDATE（YYYYMMDD） |
| QOIF | 國外當日沖銷 | bkno, ivac |

**QBal 關鍵欄位**：`BALN` 權益｜`EXAMT` 可動用餘額（下單可用）＝權益−原始保證金｜`IMAMT` 原始保證金｜`MMAMT` 維持｜`ACBAL` 本日餘額｜`UNPL` 未平倉損益。
**QBalF 關鍵欄位**：`DBALN` 本日權益｜`DTIMMRG` 部位保金｜`DTMMMRG` 維持保金｜`DWARN` 風險係數｜`DADAMT` 追繳金額。
（多幣別檢核規則、換匯折價 90%/110% 見 `docs/broker/SINOPAC_FX_MARGIN_RULES.md`）
（完整欄位：`docs/vendor/sor-api/SorApi_C.pdf` §30-33）

## 4. MDC 行情（富台指）

- 登入：`SpfMdcClient`（`spf-twn/twn_quote.py`），`PyMdcApiC.py` 封裝。
- 訂閱 `TWN.2612`/`MTWN.2612` 等 → 每 tick 寫：
  - `spf-twn/quote.json`（TWN 即時價，監控的 `twn_source=mdc` 讀它）
  - `data/sgx/twn_depth.json`、`data/sgx/mtwn_depth.json`（深度，`schema_version=1`、`source=sgx_mdc_exchange_depth`、`published_at` 每 tick、contracts 含 month/code/expiry/depth{ts,bid,ask,bid_size,ask_size}）
- 規格：`docs/vendor/mdc/MDC開發技術文件.pdf`（75 頁）。

## 5. 簽章（Cubic.CSTC）——目前的核心課題

- 元件：`spf-twn/SinoPacSorApiCA.dll`（2016，x64），exports：`LoadCert(handle, certConfig, sgnact, &errno)`、`MakeDigSgn(handle, msg, position)`。
- **官方語意（C# 範例 SorAcc.cs 的註解）**：
  - `MakeDigSgn` 的 `position`：`=0` 簽章放最前方；`<0` 不簽章直接回傳 msg；`>strlen(msg)` 回傳 `"\nInvalid msg size or iDigSgnAtMsgPos"`；回傳第 1 碼為 `\n` = 失敗訊息，否則 = 插入簽章後的內容。
  - `LoadCert` 的 caHandle **不是 thread safe**（每 thread 各建一個）。
  - 錯誤碼：0=ERR_Success、1=ERR_CertConfigFormat、2=ERR_CertStore（無法開啟憑證儲存區）、3=ERR_NoAvailCert（找不到指定 Subjects 的憑證或過期）。
- `certConfig` 格式：`任意字串:子字串1 /子字串2|子字串3`——冒號左邊忽略；右邊以 `/`、`|` 切、大寫後比對憑證 Subject。永豐用 `Cubic.CSTC.SorApi.SinoPac#DigSgnCreater:P120999583 / sinopac|84309615`。
- `LoadCert` 硬編碼開 **"My" 憑證庫**（`CertOpenSystemStoreA(NULL,"My")`）——這台 Win11 用 CNG 庫（`%APPDATA%\Microsoft\SystemCertificates\My`），舊 DLL 只認登錄型（`HKCU\...\SystemCertificates\My`）→ **ERR_CertStore(2)**。
- **替代方案（現行）**：`PySorCertHandler.py` 在 LoadCert 失敗時自動走 .NET 簽章：
  - `spf-twn/sign_helper.cs`→`sign_helper.exe`：載 CNG 庫憑證（Subject 含 P120999583）→ 訊息轉 **UTF-16LE** → `CryptSignMessage`（**attached、MD5、120B pSignPara、cMsgCert=1 憑證內嵌**）→ `CryptBinaryToStringA` 旗標 **0xC0000001**（無換行 base64）。
  - 簽章插入 `DigSgn` 欄位（第 18 欄）位置。
- **現況**：券商驗章端回 `DigSgn ERR:rcode=8042 錯誤的檔案(PKCS7)格式`——簽章是合法 PKCS7（openssl cms -verify 通過）、已照 DLL 反組譯逐項重現，剩驗章端的私有格式要求 → **待券商/全景原廠給規格**。
- 完整調查：`docs/plan/海期簽章問題紀錄.md`＋`docs/plan/SOR_SDK_FILES_MAP.md`。

## 6. Shioaji（台指期）

```python
import shioaji as sj
api = sj.Shioaji()
api.login(api_key=..., secret_key=..., force_refresh=True)   # 1.7.x 需 force_refresh
api.margin(account=api.futopt_account)   # equity/available_margin/initial_margin/...
api.contracts.futures("TXF")             # 契約
api.subscribe(contract, quote_type=sj.QuoteType.BidAsk, version=sj.QuoteVersion.v1)
```
- 監控主程式：`scripts/monitor_spread.py --daemon`（TXF bid/ask＋MDC TWN＋FinMind FX）。

## 7. 保證金（官方 2026-12-22）

| 商品 | 原始／維持 | 乘數 |
|---|---|---|
| TX 大台 | NT$701,000／538,000（TAIFEX） | NTD 200/點 |
| TWN 大富台 | US$12,210／11,100（SGX 12/21） | USD 40/點 |
| MTWN 微富台 | US$1,210／1,100（=TWN 1/10） | USD 4/點 |

- 混合部位 1 TXF : 1 TWN + 8 MTWN（=18 微等效）；原始保證金 ≈ NT$142.3萬。
- 安全水位 ≈ **NT$196.9萬**（原始＋MDD 3.44%×名目＋20% 緩衝）。
- 檢核：`scripts/margin_check.py --sor`（SOR QBal 查權益）／`--live`（Shioaji api.margin）。

## 8. 常用測試入口（spf-twn/）

| 腳本 | 用途 |
|---|---|
| `test_sor_order.py --env prod --side B --price 3000 --confirm` | 海期下單（遠價單不成交；dry-run 預設） |
| `test_sor_query.py` | 連線＋QYOpnPosF 未平倉 |
| `test_sor_new_queries.py` | QBal/QBalF/QINVF/QHOIF 試查 |
| `test_loadcert_user.py` | LoadCert 診斷（原生 PowerShell 跑） |
| `test_store_providers.py` | 憑證庫診斷 |

> 所有下單測試 = 遠價限價單（不成交）；AI 不下單，實盤需三道鎖＋人核准。
