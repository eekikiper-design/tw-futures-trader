# Dashboard Read Model（Phase 4）

> 日期：2026-11-16 ｜ 版本：0.97.0

## 1. 目的

Dashboard 不再直接讀 data/paper/risk/agent 的細節檔案，只讀一份彙總：

```text
reports/ops/read_model.json
```

## 2. 產生

```bash
python scripts/build_read_model.py
# 或
make read-model
```

## 3. 內容

```json
{
  "generated_at": "...",
  "git_commit": "...",
  "overall": "OK|WARN|ALERT",
  "data": {"overall": "OK", "checks": []},
  "paper": {"market": "TMF", "side": "SELL", "contracts": 1, "weight_error": 0.067},
  "risk": {"overall": "OK", "checks": []},
  "ops": {"overall": "OK", "alerts": [], "warnings": []},
  "agents": [],
  "research": {"latest_findings": [], "latest_experiments": []}
}
```

## 4. Dashboard API

```text
GET /api/project
```

Dashboard 新增「營運總覽」面板：

- Data / Paper / Risk / Ops
- Weight error
- Agent 排程
- 最新研究

## 5. 設計原則

- read model 是唯一整合點
- dashboard 不直接 parse 各層檔案
- read model 可被 CLI / 其他 UI / 排程重用
- 唯讀，不下單
