# 防偽進場（Anti-Fake-Entry）三規則

> 日期：2026-11-19 ｜ 版本：1.71.0 ｜ 模組：`src/tw_futures/research/entry_guard.py`

## 規則

1. 雙邊流動性深度檢核：現股 AskSize1 ≥ 目標買進張數 ×3；期貨 BidSize1 ≥ 目標放空口數 ×3
2. 排除漲跌停鎖死區間：現股距漲/跌停不足 1.5% 禁止建倉
3. 強制滑價懲罰：期貨端額外扣 1 個 Tick

## L1 報價資料契約（snapshot）

```python
snapshot = {
  "ask_size1": float|None,   # 現股委賣一張數
  "need_buy_lots": float,    # 目標買進張數
  "bid_size1": float|None,   # 期貨委買一數量
  "need_short_lots": float,  # 目標放空口數
  "price": float,            # 現股價
  "limit_up": float|None,    # 漲停價
  "limit_down": float|None,  # 跌停價
}
```

## 用法（回測引擎進場前）

```python
guard = EntryGuard(depth_multiple=3, limit_band=0.015, slip_ticks=1, tick_size=1.0)
ok, why = guard.validate(snapshot)   # 深度 + 漲跌停
if not ok:
    skip(why)
entry_px = guard.apply_slippage(ask1, +1)   # 期貨端額外 1 tick 滑價
```

## 資料缺口

- 深度檢核需要 Shioaji L1 五檔（tick）；缺資料時 `validate` 回傳 False + "缺少五檔報價"
- 漲跌停價可由前收 ×(1±10%) 計算：`compute_limits(prev_close)`
- 指數期貨（TX/MTX）無 ±10% 漲跌停，本規則主要用於「個股期貨/期現套利」

## 測試

`tests/test_entry_guard.py`：深度、漲跌停、滑價、validate 各一。
