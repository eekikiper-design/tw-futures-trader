# PBD-inspired 策略（Phase 1）

> 版本：0.6.0 ｜ 建立：2026-11-12
> 參考：德國期貨交易員 Patrick Nill 公開的 PBD 方法（Market Profile / Volume Profile / 15 分 K 方框）
> **本文件描述的是「PBD-inspired」實作，不是 Nill 的完整複製品。**

---

## 1. 來源與方法

公開資料顯示 Nill 的 PBD 方法核心是：

1. 用**週線 Volume Profile 的 70% 價值區**（VAH / VAL）定義核心交易區。
2. 用 **15 分 K 的 P / b / D 方框**描述「推動 → 盤整」的拍賣結構：
   - **P**：上漲推動後，盤整且成交量集中在區間上半部（偏多延續）。
   - **b**：下跌推動後，盤整且成交量集中在區間下半部（偏空延續）。
   - **D**：平衡，沒有明確方向。
3. 進場：方框突破、假突破收回、區間來回、價值區邊界限價單。
4. 風控：單筆風險 ≤ 1%、最低 RR 1.5、分 3 批出場、停損在方框外。

限制：P/b/D 的精確門檻、Footprint、Order Book 細節沒有完整公開，因此本實作是近似版。

參考連結：
- [FollowMyMoney One-Pager](https://followmymoney.de/wp-content/uploads/2023/06/Patrick-Nill-OnePager-2023.pdf)
- [VTAD 講座](https://www.vtad.de/rgt/volume-profile-vs-trendfolge-wie-unterschiedliche-trading-ansaetze-zum-erfolg-fuehren/)
- [PBD 中文摘要](https://podscan.fm/podcasts/zhu-dong-jiao-yi-de-yi-shu-1/episodes/ep94-k-xian-da-zhuan-kuai-breakoutpatrick-neil-de-pbd-bao-po-jiao-yi-xue)
- [PbD 結構說明](https://docs.nuvexlens.com/indicator-strategies/pbd-impulse-volume-profile-setup-alerts-dbe21f31eb3d/?locale=zh-CN)

---

## 2. Phase 1 實作範圍

| 功能 | 狀態 |
|---|---|
| 15 分 K 推動 + 盤整方框偵測 | ✅ |
| 用 box 內 Volume Profile POC 分類 P / b / D | ✅（1 分 K 近似） |
| P 向上突破做多 / b 向下突破做空 | ✅ |
| 突破後回測進場（可選） | ✅（`entry_mode=breakout_retest`） |
| ATR 停損 + RR 停利 | ✅ |
| 週線價值區過濾 | ⚠️ 已計算，預設關閉 |
| 分批出場（3 份） | ❌ 引擎目前單一出場 |
| Footprint / 委託簿 | ❌ 資料不足 |
| 假突破 / 區間 / VA 邊界限價 | ❌ Phase 2 |

參數（`src/tw_futures/strategy/pbd.py`）：

| 參數 | 預設 | 說明 |
|---|---|---|
| `box_bars` | 8 | 盤整方框 K 棒數（15 分 K = 2 小時） |
| `impulse_bars` | 3 | 推動段 K 棒數 |
| `impulse_atr` | 1.0 | 推動段最小幅度（ATR 倍數） |
| `box_max_atr` | 2.0 | 方框最大高度（ATR 倍數） |
| `entry_mode` | breakout | breakout / breakout_retest |
| `retest_bars` | 3 | 突破後最多等幾根回測 |
| `stop_buffer_atr` | 0.25 | 停損緩衝 |
| `risk_reward` | 1.5 | 停利 = 停損距離 × RR |
| `allow_short` | True | 是否允許做空 |
| `weekly_filter_mode` | breakout | off / value / breakout / poc（前一週 VA 過濾） |
| `max_box_bars` | 24 | 方框最大存活 K 棒數 |
| `min_bars` | 40 | 暖機 |

---

## 3. 怎麼跑

```bash
# 1) 下載真實期貨 1 分 K（需 .env 憑證）
python -m tw_futures download --start 2026-05-01 --end 2026-11-12

# 2) PBD 15 分 K 回測（2330 QFF）
python -m tw_futures backtest --source csv --strategy pbd_inspired \
  --interval 15 --symbols 2330 --start 2026-05-01 --end 2026-11-12

# 3) 兩標的
python -m tw_futures backtest --source csv --strategy pbd_inspired \
  --interval 15 --start 2026-05-01 --end 2026-11-12
```

---

## 4. Phase 1 結果（2023-01-03 ~ 2026-11-12）

資料：2330 QFFR1（小型台積電）15 分 K，共 456,890 根 1 分 K（約 3.8 年）。

### 4.1 週線 VA 過濾模式比較（entry_mode=breakout）

| 過濾模式 | 交易數 | 總報酬 | 最大回撤 | 勝率 | 手續費+稅 |
|---|---:|---:|---:|---:|---:|
| off（不過濾） | 103 | -9.6% | -9.9% | 29.1% | 23,820 |
| value | 79 | -5.1% | -5.6% | 34.2% | 18,458 |
| **breakout（預設）** | **30** | **-1.1%** | **-2.9%** | **40.0%** | **7,341** |
| poc | 73 | -6.0% | -6.3% | 31.5% | 17,271 |

### 4.2 突破 + 回測（entry_mode=breakout_retest）

| 過濾模式 | 交易數 | 總報酬 | 最大回撤 | 勝率 |
|---|---:|---:|---:|---:|
| off | 60 | -4.5% | -5.4% | 28.3% |
| value | 48 | -2.8% | -4.1% | 29.2% |
| breakout | 19 | **+0.3%** | -1.3% | 47.4% |
| poc | 41 | -1.6% | -3.2% | 34.2% |

解讀：
- 週線 VA 過濾（`breakout`）把交易數從 103 降到 30，最大回撤從 -9.9% 降到 -2.9%，
  顯示「只在價值區外順勢交易」能有效降低逆勢虧損。
- 但 3.8 年只有 30 筆（約 8 筆/年），統計上仍然不足；`breakout_retest` 的 +0.3%
  也只有 19 筆，不能當成策略有效的證據。
- 目前結論：**週線過濾值得保留，但 PBD 在單一標的上頻率太低，需要多標的或更低週期才能累積樣本。**

---

### 4.3 多標的組合（6 檔，2023-01-03 ~ 2026-11-12）

使用 [`config/pbd_portfolio.yaml`](../../config/pbd_portfolio.yaml)：2330、2317、2454、2308、2303、2412。

單標的各自用 1,000,000 初始資金、1% 單筆風險：

| 標的 | 交易數 | 總報酬 | 最大回撤 | 勝率 |
|---|---:|---:|---:|---:|
| 2330 | 30 | -1.1% | -2.9% | 40.0% |
| 2317 | 24 | -9.7% | -10.0% | 8.3% |
| 2454 | 5 | -2.3% | -2.3% | 20.0% |
| 2308 | 6 | -2.5% | -2.5% | 16.7% |
| 2303 | 35 | -7.0% | -7.5% | 14.3% |
| 2412 | 7 | -4.4% | -5.0% | 14.3% |

組合（6 檔共用 1,000,000 資金）：

| 風險配置 | 交易數 | 總報酬 | 最大回撤 | 勝率 | 成本 |
|---|---:|---:|---:|---:|---:|
| 每檔 1%（合計曝險 6%） | 104 | -24.96% | -25.60% | 20.2% | 21,008 |
| 每檔 1%/6（組合總風險 1%） | 43 | -2.29% | -2.40% | 23.3% | 5,747 |

指令：

```bash
python -m tw_futures --config config/pbd_portfolio.yaml backtest \
  --source csv --strategy pbd_inspired --interval 15 \
  --risk-pct 0.001667 --start 2023-01-03 --end 2026-11-12 \
  --output reports/pbd_portfolio
```

解讀：
- 多標的**沒有改善** edge；每檔 1% 風險時合計曝險 6%，虧損被放大到 -25%。
- 把組合總風險壓回 1%（每檔 1%/6）後虧損縮小到 -2.29%，但仍是負值。
- 6 檔日報酬相關性接近 0，主因是交易太稀疏（很多天平倉），不是真正的低相關分散。
- 2412 資料只有 22,498 根（流動性明顯較差），2454/2308 交易數只有 5–6 筆，樣本不足。

---

## 5. 已知限制

1. Volume Profile 用 1 分 K 的 low~high 平均分布近似，不是 tick 級。
2. P/b/D 門檻（POC 相對位置 0.55 / 0.45）是自訂值，非 Nill 原始參數。
3. 沒有 Footprint / Order Book / 基本面 overlay。
4. 沒有分批出場（3 份）。
5. 連續月 R1 有換月缺口；目前未做 back-adjust。
6. 單一標的 3.8 年僅 30 筆（過濾後）；多標的合計 43–104 筆，但仍是負期望。
7. 多標的引擎目前「每檔各自用 1% 風險」，合計曝險會隨標的數放大；組合應做 portfolio-level risk allocation。

---

## 6. Phase 2 待辦

1. 多標的組合（2330、2317、2454、2308…）以提高交易頻率與分散。
2. 假突破（failed breakout）與 VA 邊界限價單。
3. 分批出場（需引擎支援 partial exit）。
4. tick 資料改善 VP 與 Footprint 近似。
5. 更多標的與更長歷史，做 walk-forward + 成本敏感度。
6. 與 ma_cross / mean_reversion 的相關性比較。
