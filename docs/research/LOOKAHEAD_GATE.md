# 前視（Look-ahead）品質 Gate

回測結果「被接受」前，必須先過這道關卡。它檢查「訊號因果性」：
決策在時刻 `t`，只能使用 `<= t`（日線收盤訊號用 `<= t-1`）的資料。

## 為什麼需要

本專案四度踩到前視偏差，漂亮績效全部是假的：

| 策略 | 前視來源 | 修正前 → 後 |
|---|---|---|
| 趨勢 ensemble | 訊號用了未來收盤 | Sharpe 2.13 → 0.48 |
| 雙均線方向 | 用當日收盤分類當日 | t 4.31 → 0.79 |
| 法人先行 | 把同期當成領先 | 領先 +0.02 |
| 回踩短線 | 用完整時段找最低點 | Sharpe 9.06 → 1.08 |

## 使用方法

```python
from tw_futures.lookahead_gate import check, scan_source, causal_map, LookaheadGateError

# 1) 靜態掃描策略函數/程式碼
report = check(my_strategy_function)
if not report.passed:
    for v in report.violations:
        print(v)  # 列出 [NEGATIVE_SHIFT] / [IDX_EXTREMUM] / [WINDOWED_EXTREMUM]
    raise LookaheadGateError("前視違規，回測不可接受")

# 2) 因果執行 harness（金標準）
#    逐根餵 fn，只傳 bars[:i+1]；企圖抓未來會 IndexError
signals = causal_map(fn, bars)

# 3) 命令列（掃描整個腳本）
#    python -m tw_futures.lookahead_gate scripts/xxx.py
```

## 偵測的規則

| 規則 | 意義 |
|---|---|
| `NEGATIVE_SHIFT` | `shift(-N)` 引用未來資料 |
| `IDX_EXTREMUM` | `.idxmin()/.idxmax()` 用「完整時段」找極值位置（如「買在當天最低點」） |
| `WINDOWED_EXTREMUM` | `rolling(N).min()/.max()` 含當下 bar，若用於進場/停損應 `.shift(1)` |

## 人類檢查清單（回測接受前逐項勾）

1. 時刻 t 的訊號，只用 ≤ t（日線收盤訊號用 ≤ t-1）的資料？
2. 有沒有用「完整時段」的 min/max/idxmin 來訂進場價？（= 前視）
3. 有沒有 shift(-N)（未來資料）出現在訊號或標籤？
4. 分類/標籤是否用了「當日收盤」來解釋「當日報酬」？（循環論證）
5. 法人/籌碼等「盤後才公布」的資料，訊號是否 shift 1 天才用？
6. 參數（beta/均線/std）是否只用「訓練窗口」，未用全樣本？
7. 有無做「revealed vs causal」對照？

## 關鍵認知

- **OOS 切分「抓不到」訊號構造裡的前視**：若 IS/OOS 都偷看，兩段都會漂亮。
- 只有「逐行檢查訊號用了哪些當下不存在的資料」才抓得到。
- 「漂亮得不像真的」的績效（Sharpe 9、年化 +578%），先懷疑前視，不是 alpha。
