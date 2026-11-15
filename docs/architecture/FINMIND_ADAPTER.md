# FinMind 三大法人 adapter

> 日期：2026-11-15 ｜ 版本：0.40.0
> 用途：補 T86 歷史缺口，並與 TWSE 官方 T86 做 overlap 對帳

## 1. 設定

`.env`：

```dotenv
FINMIND_TOKEN=...
```

- 只從環境變數讀取
- 不進 git、不輸出 token
- Free 方案：600 次/小時（註冊會員）

## 2. Dataset

```text
TaiwanStockInstitutionalInvestorsBuySell
```

long format：

```text
date, stock_id, buy, sell, name
```

`name`：

- `Foreign_Investor`
- `Investment_Trust`
- `Dealer_self`
- `Dealer_Hedging`
- `Foreign_Dealer_Self`
- 舊資料可能有 `Dealer`

官方資料範圍：2005-01-01 ~ now。

## 3. 正規化

```text
foreign = Foreign_Investor(buy - sell)
trust   = Investment_Trust(buy - sell)
dealer  = Dealer（若存在）
          否則 Dealer_self + Dealer_Hedging
total   = foreign + trust + dealer
```

`Foreign_Dealer_Self` **不併入外資**，以對齊 T86「外陸資不含外資自營商」的定義。

## 4. 抓取

```bash
python scripts/finmind_history.py \
  --start 2023-01-03 --end 2026-11-13
```

- 每檔一次抓完整區間
- 33 檔 = 33 requests
- 快取：`data/finmind/institutional/<symbol>.csv`
- 已存在就 skip；`--force` 重抓
- 先後查 `user_info` 用量

輸出：

```text
data/finmind/
  institutional/*.csv
  all.csv
  sector_flows.csv
```

## 5. 對帳

```bash
python scripts/finmind_overlap.py
```

結果：

```text
Overlap rows: 3,967
Dates: 124
Symbols: 32
```

| 欄位 | Exact | ±1 share | Mean abs diff | Corr | Sign agree |
|---|---:|---:|---:|---:|---:|
| foreign_net_shares | 3,967 | 3,967 | 0 | 1.0000 | 100% |
| trust_net_shares | 3,967 | 3,967 | 0 | 1.0000 | 100% |
| dealer_net_shares | 3,967 | 3,967 | 0 | 1.0000 | 100% |
| total_net_shares | 3,967 | 3,967 | 0 | 1.0000 | 100% |

**124 天 overlap 全部完全相等。**

## 6. 覆蓋

- FinMind：33 檔 × 932 交易日（2023-01-03～2026-11-13）
- TWSE T86：124 天（仍受 WAF 限制）
- overlap 完全一致，因此可用 FinMind 做歷史回補、T86 做官方對帳

## 7. 使用限制

- Free/Backer/Sponsor：非商業用途
- Sponsor Pro：商業用途
- 不可再散布原始資料或架 mirror API
- 需標示資料來源 FinMind
- 不同年份的 dealer 欄位結構不同，已做相容

## 8. 指令

```bash
# 抓 33 檔
python scripts/finmind_history.py

# 只看用量
python - <<'PY'
from tw_futures.intel.finmind import FinMindClient
print(FinMindClient().usage())
PY

# overlap
python scripts/finmind_overlap.py
```
