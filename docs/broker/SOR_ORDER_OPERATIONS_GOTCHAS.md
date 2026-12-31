# SOR 下單／刪單操作坑（2026-12-31 三腿遠價單測試實錄）

> 目的：記錄三腿遠價單測試（下單 → 查回報 → 刪單）踩到的坑，供未來**人工操作**與**自動化執行**參考，避免重蹈覆轍。

## 1. 契約規格坑：MTWN 價格 ≠ TWN 的 1/10（最關鍵，導致下單失敗）

- **坑**：誤以為 MTWN（微富台指）價格是 TWN 的 1/10，把遠價設 340，結果委託失敗 `5000:委託失敗，請電洽2382-9320`。
- **事實**：MTWN 與 TWN 的**價格都是富時台灣指數點數**（約 3274–3281，幾乎一樣）；差別只在**契約乘數**（TWN = 40 USD/點、MTWN = 4 USD/點）。
- **避免**：設限價（尤其遠價）時，TWN／MTWN 用**同數量級價格**（如都設 3400）；只有「名目金額／保證金」計算才乘乘數。1 TXF : 1 TWN + 8 MTWN 的「8 MTWN」是口數比例，不是價格比例。

## 2. SOR 登入限流（「時間內超過登入次數」）

- **坑**：短時間反覆連線查詢（每次跑腳本都重新 `connect`），觸發券商登入次數限制，之後連線都回「時間內超過登入次數」，持續 15–30 分鐘。
- **避免**：**單一連線完成所有查詢／下單／刪單**，不要每次操作都重新 connect；腳本內用同一 `client` 對象循環操作。查詢類操作若發現連不上，等 15–30 分鐘再試，不要連環重試。

## 3. FrfOrd 是「累積歷史表」，不是「本次送單回報」

- **坑**：下單後查 `client.all_orders["FrfOrd"]`，看到的是歷史訂單（如當天早上的 009021/009116 實單），不是本次遠價單回報，造成誤判。
- **正確**：記住送單的**委託書號（OrgSorRID，如 012135）**，按它查回報；或像 `SorBroker._wait_for_new_order` 用「送單前訂單集合」輪詢新增訂單。

## 4. SOR 刪單 OrdID 格式（⚠️ 順序易反，實測踩坑）

- **格式**：`FrfChgQty`（Qty=0）的 OrdID = `{BrkNo}-{OrdNo}-{OrgSorRID}`，例 `F002000-970014-012135`。
- **欄位對應**：OrdNo = 券商訂單號（如 970014）、OrgSorRID = SOR 回報 ID（送單 ack 顯示、如 012135）。**OrdNo 在前、OrgSorRID 在後**。
- **實測教訓（2026-12-31）**：第一次用 `F002000-012135-970014`（OrgSorRID 在前）→ `send_order` 回 True 但 LeavesQty 不歸零、LastMessage 不變（券商找不到單、靜默忽略）。改成 `F002000-970014-012135`（OrdNo 在前）→ LastMessage 先變「Sending...」、約 60 秒後變「刪 N 口成功」、LeavesQty=0。
- **req_fields**：`["0", OrdID, ""]`（三欄）。

## 5. SOR 刪單回報延遲

- **坑**：`send_order` 返回 True，但 FrfOrd 的 `LeavesQty` 沒立即歸零（10 秒內看不到），誤以為刪單失敗。
- **正確**：刪單後等 **60 秒**（`test_sor_cancel.py` 的做法）再查 LeavesQty；歸零或 OrderSt 變非 101 即刪單成功。

## 6. PySorClient request_ack 的 big5 解碼錯誤（無害）

- **現象**：刪單回呼 `_client_on_request_ack_impl` 用 utf-8 解碼 big5 內容，拋 `UnicodeDecodeError: 0xa7`，但只是「Exception ignored on ctypes callback」，不影響 `send_order` 結果（仍回 True）。
- **影響**：無害，可忽略；若要根治，把該處 `result.decode()` 改 `result.decode("big5")`。

## 7. Shioaji 刪單

- **坑**：`api.list_trades()` 直接呼叫返回 0 筆。
- **正確**：先 `api.update_status(api.futopt_account)` 拉取帳戶訂單，再 `list_trades()` 才有交易；用 `trade.order.id` 匹配目標訂單，再 `api.cancel_order(trade)`。取消成功回報 `op_type=Cancel op_code=00`、`cancel_quantity` = 口數。

## 附：遠價單測試的通用原則

- 遠價 = 遠離市價、**不會成交**的限價單：買單遠**低**於市價、賣單遠**高**於市價（差約 100–1000 點）。
- 遠價要落在**漲跌停範圍內**（超出會被拒「委託失敗」），但又離市價夠遠保證不成交。
- 測試完畢**務必刪單清理**，否則舊委託會干擾持倉對帳。
