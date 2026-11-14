# T86 歷史批次下載器

> 日期：2026-11-14 ｜ 版本：0.35.0
> 範圍：TWSE T86 三大法人逐檔買賣超；可續傳、只存標準化欄位

## 1. 目的

T86 每天回傳全市場，原始 JSON 很大。批次下載器只保留：

- 板塊名單中的股票（預設 33 檔）
- 標準化欄位：日期、代號、名稱、外資/投信/自營商/三大法人淨買超股數

避免 1–3 年歷史把磁碟塞爆。

## 2. 用法

```bash
# 先抓 30 天，確認流程
python scripts/twse_history.py \
  --start 2026-10-01 --end 2026-11-13 \
  --sleep 1

# 續抓（已存在的日期會 skip）
python scripts/twse_history.py \
  --start 2023-01-03 --end 2026-11-13 \
  --sleep 1

# 只跑前 5 個交易日（smoke）
python scripts/twse_history.py \
  --start 2023-01-03 --end 2023-01-10 \
  --max-days 5

# 另存 raw JSON（容量很大，不建議）
python scripts/twse_history.py --start ... --raw-cache
```

## 3. 輸出

```text
data/twse/history/
  t86/
    2026-11-02.csv
    2026-11-03.csv
    ...
  t86_all.csv
  sector_flows.csv
```

- `t86/*.csv`：每日標準化 T86
- `t86_all.csv`：合併全部日期
- `sector_flows.csv`：依板塊聚合的法人流（net_shares + net_value）
- `raw/`：只有 `--raw-cache` 才會有

## 4. 續傳邏輯

- 日期區間內只跑週一到週五
- 若 `t86/YYYY-MM-DD.csv` 已存在且非空 → skip，不呼叫 API
- `--force` 強制重抓
- 假日 / 無資料：記錄在 `failed`，繼續下一個日期
- `--max-days` 可分批跑，下次再續

## 5. TWSE WAF 限流

2026-11-14 實測 1 年下載時，抓到 124/261 個交易日後 TWSE CDN 開始回：

```text
HTTP 307 + 安全性考量 / FOR SECURITY REASONS
```

這不是一般 redirect，是 WAF 阻擋。

已加入：

- `TwseRateLimited` 例外
- 批次遇到 WAF 會 `stopped_reason` 並停止，不再把剩餘日期全部打成 failed
- browser headers（User-Agent / Accept / Referer）
- 307/308 cookie redirect 處理

## 6. 注意

- T86 是**股數**，`net_value` 用本地收盤價近似。
- 只保留板塊名單中的股票；不是全市場歷史。
- 預設不存 raw JSON；若要 raw，容量會很大。
- 一次抓 1–3 年會需要不少時間；建議分批、背景執行。
- 抓完後仍需檢查 `coverage` 與日期缺口。

## 6. 驗證

- 4 個下載器測試：續傳、合併/聚合、失敗續跑、WAF 停止
- 實際 smoke：2026-11-02～11-03 成功
- 1 年實測：124/261 日後被 WAF 阻擋
- 全測試 **145 passed**
