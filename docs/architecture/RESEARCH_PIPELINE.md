# Research Pipeline（Phase 3）

> 日期：2026-11-16 ｜ 版本：0.96.0

## 1. 套件位置

```text
src/tw_futures/research/
├── trend.py       # 純訊號、部位、portfolio、metrics
└── pipeline.py    # 載入資料、跑實驗、輸出 manifest
```

## 2. 使用方式

```bash
python scripts/research_trend.py \
  --markets TX,TF,XIF,GTF \
  --target-vol 0.15 \
  --portfolio-vol 0.10 \
  --cost-bps 2
```

輸出：

```text
reports/agent_research/phase3_trend/
  metrics.csv
  returns.csv
  run.json
```

`run.json` 使用 `ExperimentManifest`，包含：

- experiment_id
- git_commit
- data_version
- params
- costs
- universe
- schema_version

## 3. 與舊 scripts 的關係

- `scripts/trend_ensemble.py` 保留 CLI，但指標邏輯 delegate 到新套件
- 既有 `from trend_ensemble import donchian, tsmom, ma, metrics` 仍可用
- 新程式應直接 import `tw_futures.research`

## 4. 驗證

Phase 3 pipeline 與舊 baseline 一致：

```text
CAGR        17.61%
Sharpe      2.1286
MDD         -6.60%
```

## 5. 下一步

- 把 `research_lookback.py`、`research_a1_weights.py` 等逐步改成 pipeline config
- 每個實驗輸出 `run.json`
- Dashboard read model 讀 `run.json` 與 metrics
