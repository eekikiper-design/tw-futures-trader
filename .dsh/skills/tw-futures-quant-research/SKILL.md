---
name: tw-futures-quant-research
description: "台灣股票期貨/台指期量化策略研究與回測驗證。Use when: 回測、walk-forward、OOS、參數網格、策略研究、交易歸因、避免過擬合、比較策略、quality gate、backtest、WF、交易策略優化。"
whenToUse: "使用者要新增/修改策略、跑回測或 walk-forward、比較策略、解讀績效、或問「這個策略能不能上線」時。"
---
# TW Futures Quant Research

## 何時使用

- 新增/修改交易策略
- 跑 backtest / walk-forward / compare
- 解讀勝率、RR、PF、MDD、期望值
- 判斷策略是否能進 paper/live

## 開工前

```bash
cd tw-futures-trader
source ../.venv/bin/activate   # 或直接用 ../.venv/bin/python
python -m tw_futures doctor
```

資料要先過 gate：

```bash
python -m tw_futures quality --symbol 2330 --start 2023-01-03 --end 2026-11-12 --gate --min-score 70
```

資料需求先查 `src/tw_futures/data/requirements.py`；策略需要的 tick/depth/VP 若資料源不支援，不要硬跑。

## 標準研究流程

1. **寫下假設與成功標準**（ex-ante，不可事後改）
   - 例：OOS 淨期望 > 0、PF > 1.2、MDD < 10%、trades > 100
2. **固定成本**：手續費、期交稅、1–2 tick 滑價
3. **IS/OOS 切開**：2023–2025 IS、2026 OOS；OOS 不調參
4. **先跑 baseline**：
   ```bash
   python -m tw_futures backtest --source csv --strategy ma_cross \
     --interval 5 --symbols 2330 --start 2023-01-03 --end 2025-12-31
   ```
5. **交易歸因**：
   ```bash
   python -m tw_futures attribution \
     --trades reports/backtest_*/trades.csv \
     --output reports/analysis/run_name
   ```
6. **Walk-forward**（若樣本足夠）：
   ```bash
   python -m tw_futures walkforward --source csv --strategy pbd_inspired --days 160
   ```
7. **OOS 驗證**：只跑一次，不改參數
8. **寫研究結論**：放到 `docs/research/`，附完整參數與失敗原因

## 不可違反的研究規則

- 不要用「勝率」單獨選策略；看**淨期望值、PF、MDD、成本後 R**。
- 不要用同一段資料調參又宣稱 OOS。
- 不要因為回測不好就放寬停損/提高 RR 硬拗；先問進場是否有 edge。
- 小樣本（< 100 筆）不能宣稱策略有效。
- QFF 小型契約的固定成本相對風險很高；2317/MTX 的 tick 成本不同。
- 連續月 R1 有換月缺口；不要把它當成可交易訊號。

## 常用檔案

- 策略 registry：`src/tw_futures/strategy/__init__.py`
- 資料需求：`src/tw_futures/data/requirements.py`
- 歸因：`src/tw_futures/attribution.py`
- 回測/WF：`src/tw_futures/engine/backtest.py`、`walkforward.py`
- 研究報告：`docs/research/`

## 失敗處理

- 0 筆交易：先查資料區間、min_bars、signal 條件，不要直接調參。
- 回測與 paper 不一致：先查 backtest/live 的 execution 差異，不要歸因於「市場變了」。
- 資料品質不足：先修資料或標記，不要用 `--no-quality-gate` 長期繞過。
