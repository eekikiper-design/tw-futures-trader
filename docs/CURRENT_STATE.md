# CURRENT_STATE.md——目前狀態基準（進場先讀）

> 最後更新：2026-12-31 18:15（LIVE 第一版已啟動）｜ 用途：**任何 session（含換模型）進場先讀這一頁**，把「現在的正確數字」當基準；其他文件如有牴觸，以本頁＋下列單一真相來源為準。
> 單一真相來源（數字以這些檔案為準）：`config/spread.yaml`、`data/sgx/position.json`、`reports/sgx/spread_signal.json`、`data/sgx/spread_monitor.csv`。

---

## 一、策略與持倉（LIVE 第一版，待命）

| 項目 | 現在值 |
|---|---|
| 策略 | TXF×TWN 價差；Z≥2 進、回歸進場 Z−1.5 出、-3% 停損、10 日窗 |
| 執行腿 | 1 TXF : 1 TWN + 8 MTWN（=18 微等效） |
| 目前持倉 | **flat 無持倉**（假倉位 2026-12-31 已平；進 LIVE 後 position.json=flat） |
| 最近 Z | -0.249（2026-12-31 夜盤，遠離進場門檻） |
| 分批平倉 | ✅ 已上線：每輪 `min(深度, 剩餘)`、停損輪次至少出 1、整批一筆＋明細檔（`paper_exit_batches.csv`） |
| 實盤 | ✅ **LIVE 第一版已啟動**（2026-12-31 18:05；三道鎖全開，live broker 已接 production，待命） |

## 二、保證金與資金（2026-12-22 官方；2026-12-31 多幣別檢核）

| 商品 | 原始／維持 | 乘數 |
|---|---|---|
| TX 大台 | NT$701,000／538,000 | NTD 200/點 |
| TWN 大富台 | US$12,210／11,100（SGX 12/21） | USD 40/點 |
| MTWN 微富台 | US$1,210／1,100 | USD 4/點 |

- 一單位原始保證金 ≈ **NT$142.3萬**（TXF 70.1萬 ＋ MTWN×18 72.2萬）。
- **安全水位 ≈ NT$196.9萬**（原始＋MDD 3.44%×名目＋20% 緩衝；使用者定案）。
- **多幣別檢核（2026-12-31 起，統一核算工廠）**：國內外帳戶都是「台幣＋美金」，用 `normalize_to_twd` 正負平衡＋10% 匯率折價（美金為正 90%、為負 110%）換算約當台幣，再對應各自保證金。規則見 [SINOPAC_FX_MARGIN_RULES.md](broker/SINOPAC_FX_MARGIN_RULES.md)。
- 檢核：`margin_check.py --sor`（QBal 台幣＋美金／QBalF 美金＋台幣）／`--live`（Shioaji 台幣）。
- 現況（2026-12-31）：國內約當 **NT$113.6萬** ✅、國外約當 **NT$114.1萬** ✅ → **雙腿都足夠，可開倉**。

> 回測基準（2026-12-28 重跑）：全期 CAGR 8.64%／Sharpe 1.65／MDD -3.44%；OOS 15.1%／2.34／PF 3.80。baseline 已修 shift1（除 look-ahead）。詳見 [CHANGELOG_2026-12-28.md](plan/CHANGELOG_2026-12-28.md)。

## 三、海期簽章（Cubic.CSTC）——✅ 已解決（2026-12-28）

| 項目 | 狀態 |
|---|---|
| 根因 | 2016 DLL 只認舊式登錄型憑證庫；這台 Win11 用 CNG 庫 → LoadCert ERR_CertStore |
| 解法 | ✅ .NET 簽章替代（`spf-twn/sign_helper.exe`：CNG 憑證→UTF-16LE→CryptSignMessage（attached/MD5/憑證內嵌）→無換行 base64） |
| 8042 簽章 | ✅ **已過**：新單回「新單 1 口OK」、委託書號 940040（2026-12-28 實測） |
| 99QB 額度 | ✅ **已解**：台/海各 100 萬（使用者調整後不再拒） |
| 全鏈路 | ✅ 新單（FrfNew）＋刪單（FrfChgQty）＋簽章＋額度 全通；測試單 940040 已刪除（「刪 1 口成功」） |
| 1 口實單來回 | ✅ 2026-12-31 通過：買 MTWN.2701 @3305.50 → 賣 @3305.75，兩筆 OrderSt=111 無 8042/99QB，P&L +US$1 |

> 實盤關卡已過（2026-12-31）：三道鎖全開＋L1 引擎 24/7 已進 LIVE。發布紀錄見 [LIVE_V1_RELEASE_2026-12-31.md](plan/LIVE_V1_RELEASE_2026-12-31.md)。

## 四、監控與自動化

| 項目 | 狀態 |
|---|---|
| 監控程序 | ✅ 運行中（`monitor_spread.py --daemon`＋twn/mtwn_quote＋8791 看板；keep-alive 每 5 分逐程序守衛） |
| watchdog | ✅ 新語意：evaluation_failed/深度缺檔/baseline 不可用 → 告警；market_closed 不告警 |
| DSH 排程 | ✅ 3 個 active（保證金檢核 30 分／日報複核 08:05／匯率更新 17:00） |
| 監控網頁 | `http://127.0.0.1:8791/sgx/txf_vs_twn_live.html` |

## 五、SOR 查詢（work_id，不需簽章）

`QBal`（國內權益）、`QBalF`（國外權益）、`QINV/QINVF`（未平倉餘額）、`QOpnPosF/QYOpnPosF`（未平倉明細/昨日）、`QHOIF`（歷史沖銷）、`QOIF`（當日沖銷）。呼叫級規格見 [SOR_API_USAGE_MANUAL.md](plan/SOR_API_USAGE_MANUAL.md)。

## 六、待辦（依優先序）

1. **問券商**：驗章 PKCS7 規格（8042）＋海期交易額度（99QB）——問法在 [海期簽章問題紀錄.md](plan/海期簽章問題紀錄.md) §六。
2. 海期入金後：margin_check 加 QBalF 國外腿；資金對照 196.9萬水位。
3. 分批平倉的紅隊複核（上線前）。
4. 拿到驗章規格 → 調整 `sign_helper.cs` 收尾海期下單。

## 七、入口文件速查

| 要什麼 | 看哪裡 |
|---|---|
| API 怎麼呼叫 | `docs/plan/SOR_API_USAGE_MANUAL.md` |
| SDK 文件對照 | `docs/plan/SOR_SDK_FILES_MAP.md` |
| 簽章調查全程 | `docs/plan/海期簽章問題紀錄.md` |
| LIVE 第一版發布 | `docs/plan/LIVE_V1_RELEASE_2026-12-31.md` |
| SOR 下單/刪單坑 | `docs/broker/SOR_ORDER_OPERATIONS_GOTCHAS.md` |
| 程式碼對應 | `docs/architecture/CODE_MAP.md` |
| 券商原始文件 | `docs/vendor/` |
