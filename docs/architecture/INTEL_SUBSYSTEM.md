# Phase 0 / Phase 1：資料補齊與 intel 子系統

> 日期：2026-11-13 ｜ 版本：0.31.0
> 狀態：Phase 0 部分完成；Phase 1 骨架完成，不含新聞、不下單

## 1. Phase 0：資料覆蓋

新增：

- [`config/sectors.yaml`](../../config/sectors.yaml)：8 個板塊、龍頭與成分股
- [`scripts/sector_data.py`](../../scripts/sector_data.py)：
  - `--download` 用 Shioaji 股票 1 分 K 補資料
  - 自動合併既有 CSV、去重、只留 08:45–13:45
  - coverage 顯示 `full / partial / missing`

實際下載後：

| 板塊 | 覆蓋 | 完整 2023–2026 | 備註 |
|---|---:|---:|---|
| 半導體 | 5/5 | 5/5 | ✅ |
| 電子製造 | 5/5 | 5/5 | ✅ |
| 金融 | 5/5 | 5/5 | ✅ |
| 航運 | 5/5 | 5/5 | ✅ |
| 電信 | 3/3 | 3/3 | ✅ |
| 塑化 | 4/4 | 1/4 | 1303/1326/6505 只有 2025+ |
| 鋼鐵/水泥 | 3/3 | 0/3 | 只有 2025+ |
| 汽車 | 3/3 | 0/3 | 只有 2025+ |

指令：

```bash
# 看覆蓋率（不登入）
python scripts/sector_data.py

# 補資料（股票 1 分 K；不送單）
python scripts/sector_data.py --download --start 2023-01-03 --end 2024-12-31
```

> 下載的是**股票** 1 分 K，不是股票期貨。實際交易前仍需解析股票期貨契約與流動性。

## 2. Phase 1：intel 子系統

新增：

- `intel/schema.py`：`DailyDecisionPacket`、`validate_packet`
- `intel/packet.py`：`DecisionPacketBuilder`、`write_packet`、`load_packet`
- `intel/loader.py`：日線載入
- `scripts/daily_intel.py`：每日決策包 CLI

### 邊界

```text
sector heat / policy
      ↓
DailyDecisionPacket (JSON)
      ↓
（未來）execution policy → risk → broker
```

目前：

- **不含新聞**：`news_available: false`, `news: []`
- **不下單**
- **不接 paper/live**

### 決策包 schema

```json
{
  "schema_version": 1,
  "as_of": "2026-11-12",
  "data_cutoff": "2026-11-12T08:30:00+08:00",
  "expires_at": "2026-11-12T13:30:00+08:00",
  "market_regime": "risk_off",
  "news_available": false,
  "news": [],
  "sectors": [],
  "candidates": [],
  "risk": {
    "max_total_positions": 3,
    "max_per_sector": 1,
    "confirm_days": 3,
    "sizing_mode": "risk",
    "max_hold_days": 10
  }
}
```

### 市場 regime gate

`SectorRotationPolicy.select()` 現在接受 `market_regime`：

- `risk_off` → 不選任何新候選
- `risk_on` / `unknown` → 依 sector confirmed inflow 選

2026-11-12 實際結果：

- 電信 `inflow`、confirmed=True
- 金融 `inflow`、confirmed=False
- 半導體/電子/塑化 `outflow`
- 市場 regime = `risk_off`
- **candidates = none**

這是刻意的：板塊 inflow 但大盤 risk_off 時，先不進場。

## 3. 使用

```bash
# 只印出
python scripts/daily_intel.py --as-of 2026-11-12

# 寫入 data/intel/
python scripts/daily_intel.py --as-of 2026-11-12 --write

# JSON
python scripts/daily_intel.py --as-of 2026-11-12 --json
```

輸出：

- `data/intel/YYYY-MM-DD.json`
- `data/intel/YYYY-MM-DD.md`

`data/intel` 目前應加入 gitignore（決策產物不進版控）。

## 4. 還沒做

- 新聞收集 / 實體標註 / 事件分類
- 法人買賣超（真正的資金流）— ✅ TWSE T86 adapter 已完成
- 台股官方類股指數（TWSE）— ✅ MI_INDEX adapter 已完成
- sector rotation 回測
- execution policy 消費決策包
- dashboard 顯示決策包

## 5. 下一步

1. 把 `data/intel` 加 gitignore
2. 用 Phase 1 決策包做 **sector rotation 日線回測**
3. 再接 TWSE 類股指數 / 法人資料
4. 新聞最後才做
