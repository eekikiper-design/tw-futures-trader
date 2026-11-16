# Risk Manager 與 Red Team Reviewer

> 日期：2026-11-16 ｜ 版本：0.83.0

## 1. Risk Manager

目的：paper/研究階段風控，只讀、不下單。

設定：`config/risk_limits.yaml`

| 限制 | 值 |
|---|---:|
| 資本 | 1,000,000 |
| 最大 gross | 1.0 |
| 最大權重誤差 | 10% |
| 最大 paper 落後 | 5 天 |
| 單一契約名目上限 | 50% |
| 必須 paper only | true |

指令：

```bash
python scripts/risk_manager.py
```

輸出：

```text
reports/risk/status.json
reports/risk/risk_report.md
```

目前：

```text
Overall: WARN
weight_error = 11.47% > 10%
其他 checks OK
```

## 2. Red Team Reviewer

目的：獨立審查研究結果，不能由 Executor 自我放行。

審查：

- lookahead / survivorship
- OOS 是否只跑一次
- 成本、roll、滑價
- 參數平原
- leave-one-market-out
- PBO/DSR
- 是否依賴單一市場/年份
- 可重現性

輸出：

```text
docs/research/agent/REVIEWS.md
```

判定：

- PASS
- CONDITIONAL
- REJECT

## 3. 排程

- Risk Manager：週一～五 18:50
- Data Steward：週一～五 18:30
- Ops Monitor：週一～五 18:45
- Red Team：每週一 19:00（研究 18:00 後）
- 策略研究：每週一 18:00

## 4. 人類護欄

- Risk Manager 不能下單
- Red Team 不能改研究結果
- 都不能改 config/src
- live 仍需 Lead/人類批准
