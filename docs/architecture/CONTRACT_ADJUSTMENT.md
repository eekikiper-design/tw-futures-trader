# 股票期貨契約調整資料

> 日期：2026-11-17 ｜ 版本：1.12.0

## 1. 來源

- `https://openapi.taifex.com.tw/v1/ContractAdj`
- `https://openapi.taifex.com.tw/v1/SSFAdjustedInfo`
- `https://openapi.taifex.com.tw/v1/SSFRefferedOpeningPrice`

## 2. 抓取

```bash
python scripts/fetch_contract_adj.py
```

輸出：

```text
data/contract_adj/
  contract_adj.csv
  ssf_adjusted_info.csv
  ssf_referred_opening_price.csv
  latest.json
```

## 3. 用途

- 除權息 / 增減資時，契約乘數、開盤參考價會變
- 股票期貨連續合約需依調整重新計算
- 目前只抓到 snapshot（近期調整），非完整歷史

## 4. 更新政策

- 契約調整是事件驅動（除權息季、增減資）
- Data Steward 每日檢查 `latest.json` 的 fetched_at：
  - ≤45 天 OK
  - 46–120 天 WARN
  - >120 天 CRITICAL
- WARN/CRITICAL 時自動 `fetch_contract_adj.py`

## 5. 限制

- OpenAPI 只回傳近期/當前調整，不含完整歷史
- 完整歷史需另外從公告/歷史資料補
- 尚未把調整接回 `taifex_continuous.py` 的連續合約建置

## 6. 整合狀態

- ✅ `tw_futures.adjustment`：讀調整事件 + 後向調整
- ✅ `scripts/taifex_continuous_adjusted.py`：輸出到 `data/taifex/continuous_adj`
- 本次：245 檔中 **33 檔有調整事件**，已後向調整
- ⬜ 尚未把 `continuous_adj` 切換為正式 `continuous`

## 7. 下一步

1. 驗證 `continuous_adj` 的 gap 是否消失（與 `continuous` 比較）
2. 補完整歷史調整（若回測需要）
3. Risk/Execution 用調整後契約規格
4. 驗證通過後再切換正式目錄
