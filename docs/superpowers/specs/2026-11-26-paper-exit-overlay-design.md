# Paper 出場覆蓋層（停損 + ATR 移動停利 + 誤差平倉）設計

> 日期：2026-11-26 ｜ 狀態：已實作；驗證結果見 `docs/research/PAPER_EXIT_OVERLAY.md`（`exit.enabled` 仍為 false） ｜ 影響範圍：`scripts/paper_daily.py`、`config/paper_small.yaml`、新增 `src/tw_futures/paper_exit.py`、新增 `scripts/backtest_paper_exit.py`

## 1. 問題

`scripts/paper_daily.py` 只用趨勢 ensemble 的目標權重決定口數，**沒有任何出場規則**，因此：

1. 部位要等訊號翻向才平倉，中途的有利走勢完全無法鎖住。
   例：2026-11-13 進場 SELL 1 口 @ 36,327.05，11-20 最大有利 5,539 點，11-24 回吐到 1,729 點，隔天又回到 3,678 點。
2. 口數取整有 `contracts = 1` 下限（`paper_daily.py` 第 80 行），當 `|目標口數| < 0.5` 時仍持 1 口，造成實際曝險長期高於目標（2026-11-25 誤差 -0.93pp 且無法歸零）。
3. 上述兩個問題都在「不可執行的狀態下累積」：沒有出場、也沒有把誤差收斂。

## 2. 決策

在 paper 每日計算流程中，於「目標權重 → 口數」之後、寫入 state 之前，插入一層**出場覆蓋層**：

```text
趨勢 ensemble → target weight → raw contracts → [出場覆蓋層] → final contracts/side
                                                     ├─ 硬停損（即時）
                                                     ├─ ATR 移動停利（優化停利）
                                                     └─ 誤差平倉（小於半口且扣成本仍獲利）
```

出場只會把部位往 0 收（`|final| <= |raw|`），**不會放大口數、不會反向**。

## 3. 出場規則（v1 參數）

| 規則 | 觸發條件 | reason |
|---|---|---|
| 硬停損 | 不利幅度 ≥ `2.0 × ATR20`（自 entry 起算） | `stop_loss` |
| 移動停利 | MFE ≥ `1.0 × ATR20` 後啟動；回吐 ≥ `1.0 × ATR20` | `trail_take_profit` |
| 誤差平倉 | `\|raw_contracts\| < 0.5` 且 `excursion ≥ 交易成本（點）` | `rounding_flat` |

- `excursion = (close − entry) × side_sign`（正 = 有利）。
- `ATR20` = TMF 日線 `ATR(20)`（True Range 20 日均）。2026-11-26 實測 1,869 點（5.52%）。
- 交易成本（點）：手續費 50×2 + 期交稅 0.00002×名目 + 滑價 1 tick×2 ≈ **13 點**，以 config 計算而非硬編。
- **停損後鎖定期**：`stop_loss` 出場後 `lock_days = 2` 個交易日內即使訊號仍同向也不重新進場（避免停損當天又被訊號拉回）。
- 移動停利與誤差平倉不受鎖定期影響。

## 4. 狀態與資料

`paper_state.json` 新增欄位（向後相容，舊檔缺欄位視為 0/None）：

| 欄位 | 型別 | 說明 |
|---|---|---|
| `mfe_points` | float | 本筆部位最大有利幅（點，≥0） |
| `mae_points` | float | 本筆部位最大不利幅（點，≥0） |
| `trail_armed` | bool | 移動停利是否已啟動 |
| `exit_reason` | str \| null | 當日出場原因；未出場為 null |
| `lock_until` | str \| null | 停損鎖定到期日（YYYY-MM-DD） |

- 部位歸零時 `mfe_points`/`mae_points`/`trail_armed` 重置，`entry_price` 清為 null。
- 已實現損益沿用既有 `compute_fill_event` + `fills.jsonl`（口數由 1→0 會自動產生平倉事件並累計 `realized_pnl_twd`）。

## 5. 整合點（`paper_daily.py`）

```python
decision = decide_exit(state=prev_exit_state, side=side, entry=entry, close=ref_price,
                       atr=atr20, raw_contracts=raw_contracts, cost_points=cost_points)
if decision.exit:
    contracts, side, actual_weight = 0, "FLAT", 0.0
```

- 位置：在 `main()` 中、`build_record()` 之後改寫 record，維持 `build_record` 為純函式。
- `--no-exit` flag 可單次停用（除錯用）。
- config 新增 `exit:` 區塊（`enabled: false` 預設，OOS 驗證通過後才開）：

```yaml
exit:
  enabled: false
  stop_atr: 2.0
  trail_atr: 1.0
  arm_atr: 1.0
  lock_days: 2
  flat_fraction: 0.5
```

## 6. 驗證（先驗證、後啟用）

新增 `scripts/backtest_paper_exit.py`，同一份 TMF 日線（`data/taifex/index/TMF_rolladj.csv`）與同一組訊號，比較：

| 變體 | 內容 |
|---|---|
| baseline | 現行邏輯（無出場、含 1 口下限） |
| stop | baseline + 硬停損 + 鎖定期 |
| trail | baseline + 移動停利 |
| both | 停損 + 移動停利 |
| both_flat | both + 誤差平倉 |

- IS：2015-01-01～2023-12-31（參數只在此挑選）
- OOS：2024-01-01～2026-11-26（**只跑一次，不改參數**）
- 成本：手續費 50/邊、期交稅 0.00002、滑價 1 tick/邊。
- **事前成功標準**（寫下即不可事後修改）：
  1. OOS Sharpe ≥ baseline Sharpe
  2. OOS MaxDD 優於 baseline 至少 2pp
  3. OOS 淨報酬（扣成本）≥ baseline
  4. 參數懸崖檢查：`stop_atr` 1.5/2.5、`trail_atr` 0.75/1.25 的 OOS 表現不得崩壞（Sharpe 差距 ≤ 0.3）
- 未達標 → `exit.enabled` 保持 false，結論寫回 `docs/research/`，不勉強啟用。

## 7. 測試

`tests/test_paper_exit.py`（純函式、不碰檔案）：

1. 不利 2×ATR → `stop_loss`
2. 不利 1.9×ATR → 不出場
3. MFE 1.5×ATR 後回吐 1×ATR → `trail_take_profit`
4. MFE 未達 1×ATR 就回吐 → 不出場（未啟動）
5. `raw_contracts = 0.4` 且獲利 ≥ 成本 → `rounding_flat`；同條件但虧損 → 不出場
6. 停損後 2 個交易日內 → 不進場；第 3 日恢復
7. 部位歸零後 state 重置、entry 清空

## 8. 風險與回滾

- **移動停利在震盪盤會提早出場**，可能降低趨勢策略的右尾；以 IS/OOS 檢驗，未過就不啟用。
- 日線收盤判定 ≠ 盤中觸價，實際停損價可能更差（跳空）；backtest 以收盤價成交，屬**樂觀估計**，文件需註明。
- 回滾：`exit.enabled: false`（或 `--no-exit`）即回到現行行為；狀態檔新增欄位不影響舊讀取。

## 9. 不做（YAGNI）

- 分批出場、加碼、時間停損、動態 ATR 倍數網格：等 v1 驗證有正向貢獻再說。
- 不改進場訊號（Donchian/TSMOM/MA 的檢討另案，見 `STRATEGY_STATUS.md`）。
- 不動 backtest engine 與 broker。
