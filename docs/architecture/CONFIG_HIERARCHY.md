# Config 單一入口（Phase 2）

> 日期：2026-11-16 ｜ 版本：0.95.0

## 1. 入口

```text
config/project.yaml
  includes:
    trading:   config.yaml
    portfolio: portfolio.yaml
    risk:      risk_limits.yaml
    paper:     paper_small.yaml
```

程式：

```python
from tw_futures.project_config import load_project_config
cfg = load_project_config()
```

檢查：

```bash
python -m tw_futures.project_config
# 或
python scripts/config_check.py
```

## 2. 驗證項目

- mode 合法
- symbols 非空
- target vol 在 (0,1)
- markets 非空
- max_gross_exposure > 0
- **capital_twd 在 portfolio/risk/paper 必須一致**

目前：

```text
capital_twd = 2,000,000
target_vol = 10%
markets = TX/TF/XIF/GTF
paper = TMF
```

## 3. 相容性

- 既有 `Config.load("config/config.yaml")` 不變
- 既有 scripts 仍可讀個別 yaml
- 新程式應優先使用 `load_project_config()`

## 4. 下一步

- 將 `portfolio_cost_model.py`、`paper_daily.py`、`risk_manager.py` 逐步改用 project config
- 把 config schema 寫成 JSON Schema / pydantic（可選）
- dashboard read model 使用同一份 project config
