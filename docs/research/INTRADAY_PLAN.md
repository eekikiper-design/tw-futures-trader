# 日內策略研究計畫（資料到位後執行）

> 日期：2026-11-18 ｜ 版本：1.64.0 ｜ 狀態：等待 1 分K 資料

## 1. 資料前置

- Shioaji `api.kbars()` 只提供 1 分K（重採樣 5 分K），單次查詢 ≤30 天
- 目前 API Key 缺正式權限（"Token doesn't have production permission"）
- 需使用者完成永豐正式權限簽署後才能抓取

## 2. 資料格式

`data/intraday/TXF_1min.csv`（MTX 同）：

```text
datetime,open,high,low,close,volume
2026-01-05 08:45,23000,23012,22990,23005,120
```

## 3. 策略（已寫好，`scripts/backtest_intraday.py`）

1. ORB_30m：開盤 30 分區間突破，停損另一端，停利 0.5×區間，收盤平倉
2. FirstHour_60m：開盤 60 分區間突破
3. 3Bar_MA21：5 分K 三根突破 + MA21 趨勢濾網
4. Hourly_VCP：把日線 VCP 邏輯（Stage2 趨勢 + 波動收縮 + 縮量 + 放量突破）套到 5分K/小時K，驗證「換頻率是否仍有正期望值」

## 4. 滑價/成本對照（強制）

每策略都跑 slip = 0 / 1 / 2 tick 三層；成本含每口手續費 + 稅。

> 依「ORB 驗屍報告」：零滑價 PF 5.32 → 1 tick 滑價 PF 0.42。
> 只有「1～2 tick 後仍為正」的結果才可信。

## 4.5 Hourly_VCP 備註

- VCP 換頻率 = 換成另一個策略，結果不能從日線直接推論
- 需同時比較「日線 VCP」vs「小時線 VCP」的風險調整後績效
- 注意：小時線交易次數暴增，成本/滑價侵蝕是主要風險

## 5. 驗證門檻

- 1 tick 滑價後 PF ≥ 1.3 且 OOS 為正
- 樣本 ≥ 200 筆
- 不因結果調參硬拗
