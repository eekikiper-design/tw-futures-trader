# Shioaji Simulation Smoke Test

> 日期：2026-11-13 ｜ 腳本：`scripts/shioaji_smoke.py`

## 安全預設

- 預設 **dry-run**：不登入、不送單。
- `--run` 才登入，且只允許 `simulation=True` / `production=False`。
- `--place-order` 才送 1 口 IOC。
- 預設送 **不可成交限價**（測試委託/取消，不成交）。
- `--marketable` 才送可成交限價（仍為 simulation）。
- `ENABLE_LIVE_TRADING=true` 時拒絕執行送單。

## 用法

```bash
# 1) dry-run：只印出檢查項目
python scripts/shioaji_smoke.py

# 2) 登入 + 唯讀 checks（不送單）
python scripts/shioaji_smoke.py --run

# 3) 加送 1 口不可成交 IOC（測試委託/取消）
python scripts/shioaji_smoke.py --run --place-order

# 4) 可成交 IOC（仍為 simulation；會產生模擬成交）
python scripts/shioaji_smoke.py --run --place-order --marketable

# JSON 輸出
python scripts/shioaji_smoke.py --run --json
```

需要本機 `.env`：

```dotenv
SJ_API_KEY=...
SJ_SEC_KEY=...
```

**不要把金鑰貼到對話或 commit。**

## 檢查項目

| 步驟 | 內容 | 失敗/跳過條件 |
|---|---|---|
| S1 | import / version | 套件未安裝 |
| S2 | simulation login | 缺金鑰、production、無 futopt_account |
| S3 | contract resolve | 找不到契約 |
| S4 | snapshot | 非交易時段 SKIP |
| S5 | tick/bidask | 非交易時段或逾時 SKIP |
| S6 | kbars | 區間無資料 SKIP |
| S7 | place 1-lot IOC | 非交易時段 SKIP；Failed/Rejected FAIL |
| S8 | cancel | 只有未成交且仍 pending 才取消 |
| S9 | margin/positions | margin 失敗 SKIP/FAIL |
| S10 | session close | close 失敗 FAIL |

## 目前狀態

腳本已建立，**尚未執行**。需要你的模擬帳號/金鑰在本機跑。

## 注意

- 非交易時段執行時，S4/S5/S7 會 SKIP，這是正常的。
- `S7` 預設不可成交限價，不會產生模擬部位；`--marketable` 才會。
- 結果不是「live-ready」證明；只驗證 API 連線/欄位/委託流程。
- 執行後請把終端輸出（不含金鑰）貼回來，我再判讀。
