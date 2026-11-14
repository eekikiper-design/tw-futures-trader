# 板塊熱力 / 龍頭輪動（第一版）

> 日期：2026-11-13 ｜ 版本：0.30.0
> 狀態：研究層，尚未接 paper/live

## 1. 目的

用「板塊資金流 proxy」決定要不要進入該板塊，再從龍頭名單選股，避免單壓一檔。

## 2. 重要限制：這不是法人資金流

Shioaji 沒有直接的三大法人買賣超/資金流欄位。這裡的「資金流」是：

- 價格動能（5 / 20 日）
- 成交量動能（5 日 vs 20 日）
- 廣度（站上 SMA20 的成分股比例）
- 相對大盤強弱（MTX）

**它是量價 proxy，不是實際資金流。**

## 3. 板塊與龍頭名單

`config/sectors.yaml`：

| 板塊 | 龍頭 |
|---|---|
| 半導體 | 2330 台積電、2454 聯發科、2303 聯電 |
| 電子製造 | 2317 鴻海、2308 台達電、2382 廣達 |
| 金融 | 2881 富邦金、2882 國泰金、2891 中信金 |
| 航運 | 2603 長榮、2609 陽明、2615 萬海 |
| 電信 | 2412 中華電、3045 台灣大、4904 遠傳 |
| 塑化 | 1301 台塑、1303 南亞、1326 台化 |
| 鋼鐵/水泥 | 2002 中鋼、1101 台泥、1102 亞泥 |
| 汽車 | 2207 和泰車、2201 裕隆、2204 中華 |

> 不是每個代碼都有流動性足夠的股票期貨；實際交易前要再解析契約與成交量。

## 4. flow_mode

`SectorHeatMonitor` 支援：

- `price_volume`：原本的量價 proxy
- `institutional`：20 日法人淨買超金額 ÷ 20 日成交金額
- `blended`：0.6 × 價量 + 0.4 × 法人

沒有足夠法人資料時，institutional-only 會 fallback 價量；不會假裝有真資金流。

## 5. 演算法

```text
score =
  0.40 × tanh(ret20 / 10%)
+ 0.25 × tanh((volume_ratio - 1) / 0.5)
+ 0.20 × (2 × breadth - 1)
+ 0.15 × tanh(relative_strength / 5%)
```

狀態：

- `inflow`：score >= 0.35、ret20 > 0、breadth >= 50%
- `outflow`：score <= -0.35、ret20 < 0
- `neutral`：其他
- `insufficient`：少於 2 檔有效資料

確認規則：

- 連續 `confirm_days`（預設 3）都是 `inflow`
- 當天也必須是 `inflow`

## 5. 龍頭選擇

`SectorRotationPolicy`：

- 只選 `confirmed_inflow` 的板塊
- 龍頭需：
  - `close > SMA20`
  - 20 日報酬 > 0
- 每個板塊最多 1 檔
- 總持倉最多 3 檔
- 去重

這是 selection policy，不是下單引擎。

## 6. 目前資料覆蓋

`data/bars` 只有：

```text
2303, 2308, 2317, 2330, 2412, 2454
```

所以：

- 半導體：3/5 覆蓋
- 電子製造：2/5 覆蓋
- 電信：1/3，`insufficient`
- 金融/航運/塑化/鋼鐵/汽車：0 覆蓋，`insufficient`

2026-11-12 實際輸出：

```text
semiconductor  outflow  score -0.445  ret20 -16.41%  breadth 0%
electronics    outflow  score -0.415  ret20 -14.80%  breadth 0%
selected: none
```

## 7. 用法

```bash
# 看目前板塊熱力
python scripts/sector_heat.py

# 指定日期
python scripts/sector_heat.py --as-of 2025-06-30

# JSON
python scripts/sector_heat.py --json
```

## 8. 還沒做

- 補齊各板塊的日線資料（這是目前最大瓶頸）
- 驗證哪些龍頭真的有流動性足夠的股票期貨
- 用 sector heat 做日線輪動回測
- 加法人買賣超 / 成交金額 / 市場宽度等更接近資金流的資料
- 把 policy 接進 paper/live（目前不建議）

## 9. 下一步

1. 補 `data/bars` 到每個板塊至少 3 檔
2. 用 `sector_heat` 做日線輪動回測
3. 跟 buy-and-hold / random selection 比較
4. 有 alpha 才談 paper
