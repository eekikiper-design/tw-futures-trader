# SOR SDK 文件全覽 MAP（長期紀錄）

> 建立：2026-12-24 ｜ 用途：把 SorAPI SDK 全部文件、查詢 work_id、保證金數字、簽章調查證據做成一張對照總表，供任何 session（含換模型）快速接續。
> **要「實際調用 API」請看使用手冊**：[SOR_API_USAGE_MANUAL.md](</C:/Users/User/OneDrive/Documents/deepseek-harness/default-workspace/tw-futures-trader/docs/plan/SOR_API_USAGE_MANUAL.md>)（連線/登入/下單 19 欄位/查詢 work_id/簽章替代/保證金/測試入口，自含式）。本 MAP 是「文件級」對照，使用手冊是「呼叫級」規格。
> **文件副本已收進工作空間**：`docs/vendor/`（依類別分 sddor-protocol／sor-api／sor-query／sor-tables／sor-codes／mdc）。下方表格的「本地副本」欄指到這些路徑；原始出處列於「原始位置」。
> 原始 SDK 在 `C:\Users\Public\tw-futures-trader\SorAPI.20231025\`；簽章元件在 `spf-twn\`。

---

## 一、SDK 文件 ↔ 內容 ↔ 發現（對照 MAP）

| 文件（本地副本） | 原始位置 | 層級 | 內容 | 簽章相關 | 有用發現 |
|---|---|---|---|---|---|
| [SORSAPISocketProtocol.pdf](</C:/Users/User/OneDrive/Documents/deepseek-harness/default-workspace/tw-futures-trader/docs/vendor/sor-protocol/SORSAPISocketProtocol.pdf>)（14頁，另有 .docx） | Doc-文件\ | 傳輸封包 | 登入/下單/回補/查詢的封包格式（msgCode 0x80-0x84） | ✅ 僅一句「簽章後 BASE64 字串裡的 `\n` `\r` 拿掉」 | 下單 2 行格式（`ReqSeqNo␁ReqTableID␊`＋欄位行） |
| [SorAPI_FIX4.4 SPEC _V1R5.doc](</C:/Users/User/OneDrive/Documents/deepseek-harness/default-workspace/tw-futures-trader/docs/vendor/sor-protocol/SorAPI_FIX4.4 SPEC _V1R5.doc>)（31頁） | Doc-文件\ | FIX 訊息 | New Order(D)/Cancel(G,F)/Multileg(AB)/ExecReport(8) 的 tag 定義 | ❌（命中皆為 SenderCompID 等欄位名） | Side=1買/2賣、OrdType=2限價、TIF=0 DAY、PosEff=O/C/A/D |
| [SorApi_C.pdf](</C:/Users/User/OneDrive/Documents/deepseek-harness/default-workspace/tw-futures-trader/docs/vendor/sor-api/SorApi_C.pdf>)（39頁） | Doc-文件\ | C API | 用法＋欄位表＋**查詢作業定義** | sgnact＋`SinoPacSorApiCA.dll` 初始化 | **QBal/QBalF 完整欄位定義（§30-33）** |
| [SorApi_C#_V1R6.docx](</C:/Users/User/OneDrive/Documents/deepseek-harness/default-workspace/tw-futures-trader/docs/vendor/sor-api/SorApi_C#_V1R6.docx>)（35頁） | Doc-文件\ | C# API | 同上（C# 版） | 同上 | `MakeRequestString(flds, tableID, account, DigSgn欄位索引)` |
| [SorApi_20160216.xls](</C:/Users/User/OneDrive/Documents/deepseek-harness/default-workspace/tw-futures-trader/docs/vendor/sor-tables/SorApi_20160216.xls>) | Doc-文件\ | 表格定義 | 17 工作表（Index＋Twf/Frf 的 REQ/ORD/DDS/RPT） | DigSgn 欄位位置（FrfNew 索引 18） | **FrfNew = 19 欄位**、表格 ID=4、msgCode=0x81 |
| [參考範例_SorApiCSTester查詢.pdf](</C:/Users/User/OneDrive/Documents/deepseek-harness/default-workspace/tw-futures-trader/docs/vendor/sor-query/參考範例_SorApiCSTester查詢.pdf>)（2頁） | Doc-文件\ | 查詢範例 | work_id 參數範例 | ❌ | **QBal/QBalF/QINV/QINVF/QHOIF/QOpnPosF 的 work_id 明列** |
| [SorApiCSTester查詢使用範例.docx](</C:/Users/User/OneDrive/Documents/deepseek-harness/default-workspace/tw-futures-trader/docs/vendor/sor-query/SorApiCSTester查詢使用範例.docx>) | Doc-文件\ | 查詢範例 | 同上（docx 版） | ❌ | 同上 |
| [【API參考】選擇權下單對照範例.xlsx](</C:/Users/User/OneDrive/Documents/deepseek-harness/default-workspace/tw-futures-trader/docs/vendor/sor-codes/【API參考】國內外選擇權下單對照範例.xlsx>) | Doc-文件\ | 代碼 | 報價碼↔下單碼 | ❌ | 國內 `TXF.1808→TXFH8`（期交所規則）；國外同碼 |
| [參考_代碼對照 .xlsx](</C:/Users/User/OneDrive/Documents/deepseek-harness/default-workspace/tw-futures-trader/docs/vendor/sor-codes/參考_代碼對照 .xlsx>) | Doc-文件\ | 代碼 | 24 交易所＋457 品種＋19.8萬 品種月份 | ❌ | SMX=新加坡交易所、TAIFEX、TWSE |
| [台灣期交所複式單商品編碼規則.docx](</C:/Users/User/OneDrive/Documents/deepseek-harness/default-workspace/tw-futures-trader/docs/vendor/sor-codes/台灣期交所複式單商品編碼規則.docx>) | Doc-文件\ | 代碼 | 複式單（價差單）編碼規則 | ❌ | 跨月價差單會用到 |
| [MDC開發技術文件.pdf](</C:/Users/User/OneDrive/Documents/deepseek-harness/default-workspace/tw-futures-trader/docs/vendor/mdc/MDC開發技術文件.pdf>)（75頁） | mdcapi_0.9.14.10\ | 行情 API | libMDCApi 訂閱/快照/深度 | ❌（行情層，無簽章） | 對應已使用的 twn_quote/mtwn_quote |

**結論**：PKCS7 內部格式（版本／摘要／本文編碼／屬性）**在所有 SDK 文件裡都不存在**——是 DLL 與全景/Cubic 驗章端的私有約定。

## 一之二、SDK 覆蓋狀態（2026-12-24 盤點，292 個檔案）

| 類別 | 狀態 |
|---|---|
| Doc-文件 技術文件（~20 份） | ✅ 內文全讀；副本在 `docs/vendor/` |
| 範例程式碼（簽章相關） | ✅ `SorAcc.cs` 已讀（MakeDigSgn 官方語意：position=0 最前／<0 不簽／>strlen 報錯；錯誤碼 0-3；caHandle 非 thread safe）；`SorApi.cs`、`SorApiTester_C.c` 確認無簽章呼叫 |
| 權益數欄位對照（SorApi查詢權益數欄位中文意思_20190507.xlsx） | ✅ 已讀（QBal 中英欄位：Net=權益數、InitMargin=原始保證金、Cash=可動用、Balance=本日餘額…），副本在 `docs/vendor/sor-query/` |
| 憑證管理（_ca_user_text.txt／SinopacCAUser.pdf） | ✅ 已讀（憑證申請/展期/註銷流程，無 PKCS7 規格），副本在 `docs/vendor/ca/` |
| PySor.zip（官方 Python 範例） | ✅ = spf-twn 正在用的那套（16 檔） |
| 法律文件（風險預告書/同意書 ×3） | ⬜ 未讀（無技術價值） |
| 封存/資料（0_封存 46MB、28MB tar.gz） | ⬜ 未讀（歷史封存） |
| MDC SDK 套件（.7z/.tar.gz） | ⬜ 未讀（二進位；技術文件已讀） |
| 二進位 DLL | ✅ 已反組譯（LoadCert/MakeDigSgn 完整流程） |

---

## 二、查詢 work_id 總表（2026-12-24 實測）

> 推翻 2026-12-18「權益 work_id 不公開（340 候選全失敗）」舊結論。

| work_id | 用途 | 參數 | 實測 |
|---|---|---|---|
| **QBal** | 國內權益數查詢 | `bkno`、`ivac`、`MCODE`（NTX=台幣本位/USD=美金本位/USX=約當美金） | ✅ 可用 |
| **QBalF** | 國外權益數查詢 | `bkno`、`ivac`、`CURRENCY`（ALL/USD/NTD/JPY/HKD） | ✅ 可用（海期未入金前回 0 筆） |
| QINV／QINVF | 國內／國外未平倉餘額 | `bkno`、`ivac` | ✅ |
| QOpnPosF／QYOpnPosF | 國外未平倉明細／昨日部位 | `bkno`、`ivac` | ✅ |
| QHOIF | 國外歷史沖銷 | `bkno`、`ivac`、`SDATE`、`EDATE` | ✅ |
| QOIF | 國外當日沖銷 | 同上 | 未測 |

### QBal 回傳欄位（SorApi_C.pdf §30-31）

`BALN` 帳戶權益數｜`EXAMT` **可動用餘額（下單可用）＝權益−原始保證金**｜`IMAMT` 原始保證金｜`MMAMT` 維持｜`ADAMT` 追繳｜`ACBAL` 本日餘額｜`UNPL` 未平倉損益｜`RPRL` 平倉損益｜`EXRATE` 匯率（NTD 時為 NTD→USD）

### QBalF 回傳欄位（§33）

`DBALN` 本日權益｜`DBALNE` 可委託額｜`DBALNC` 本日餘額｜`DLBALN` 昨餘｜`DTIMMRG` 部位保金｜`DTMMMRG` 維持保金｜`DWARN` 風險係數｜`DADAMT` 追繳金額｜`DERATE` 匯率｜`Outmoney` 可網路出金

### 實測快照（2026-12-24 23:27）

- QBal（NTX）：BALN=**NT$51,000**、EXAMT=51,000、IMAMT=0、ACBAL=51,000（使用者確認正確：今日完成約定轉帳，**下周入金**）。
- QBal（USX）：BALN=USD 1,543.44、EXRATE=0.0302。
- QBalF：0 筆（海期未入金）。

---

## 三、保證金對照（2026-12-24 更新至官方最新）

| 商品 | 舊（2026-03 專案） | 新（2026-12-22 官方查證） |
|---|---|---|
| TX 大台 原始／維持 | 412,000 | **701,000／538,000**（TAIFEX 8/12 生效） |
| TWN 大富台 原始／維持 | US$9,130 | **US$12,210／11,100**（SGX 12/21 生效） |
| MTWN 微富台 原始／維持 | US$913 | **US$1,210／1,100**（= TWN 1/10） |
| TWN 乘數 | （未證實 40） | **USD 40/點**（使用者提供，證實 MTWN=4 的假設） |
| 安全水位 | ≈195.6萬（30% 緩衝） | **≈196.9萬**（原始 142.3萬＋MDD 26.2萬＋**20% 緩衝** 28.5萬；使用者定案） |

> 更新位置：`config/spread.yaml` margin 段、`margin_sizing.py` 預設、`BROKER_MARGIN_NOTES.md`、`TODO.md`。

---

## 四、簽章 8042 調查證據鏈（問券商時直接貼）

1. **客戶端反組譯還原**（agent-4，SinoPacSorApiCA.dll）：
   - `MakeDigSgn(handle, msg, position)`：msg 存 handle[0x80] → `mbstowcs_s` 轉 **UTF-16LE** → `CryptSignMessage`（**attached**、**MD5**、pSignPara=&handle[8]＝**120B 結構**、**cMsgCert=1 憑證內嵌**）→ `CryptBinaryToStringA` 旗標 **0xC0000001**（無換行）→ 插入 DigSgn 位置。
2. **.NET 重現**（`spf-twn/sign_helper.cs`→exe）：產出合法 PKCS7，**openssl `cms -verify` 通過**（"CMS Verification successful"）。
3. **SDK 文件全掃**：無 PKCS7 規格（見本 MAP 第一節）。
4. 券商驗章回應演進：8051「無本文」→ 8042「錯誤的檔案(PKCS7)格式」（本文已被認出，格式仍差一步）。

→ 待券商／全景原廠提供驗章端 PKCS7 精確規格或新版簽章元件。

---

## 五、今日（2026-12-24）完成事項總覽

| 項目 | 狀態 |
|---|---|
| 夜盤監控中斷修復（watchdog 告警盲點＋Shioaji 重連＋keep-alive 逐程序守衛＋mtwn 重試） | ✅ 上線 |
| 分批出場（深度不足改分批、停損優先、整批一筆＋明細檔） | ✅ 上線（PAPER） |
| 保證金更新（官方最新＋安全水位 196.9萬） | ✅ 上線 |
| margin_check `--sor`（QBal 直接查權益） | ✅ 上線 |
| SDK 文件全掃＋work_id 打通 | ✅ |
| 簽章 8042 | ⏳ 待券商規格 |
| 交易額度 99QB | ⏳ 問券商 |
