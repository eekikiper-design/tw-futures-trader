# Canonical Data Contracts（Phase 1）

> 日期：2026-11-16 ｜ 版本：0.94.0 ｜ schema_version：1.0

## 1. 目的

讓 Shioaji / FinMind / TAIFEX / CSV 的資料，在進入 research/backtest/execution 前先正規化成同一 schema。

## 2. BarRecord

```python
BarRecord(
    symbol="2330",
    ts=datetime(...),      # tz-aware Asia/Taipei
    open=100.0,
    high=103.0,
    low=99.0,
    close=102.0,
    volume=1000.0,
    interval="1d",
    source="finmind",
)
```

規則：

- `ts` 必須 tz-aware
- `high >= low`
- 價格 > 0
- `volume >= 0`
- 輸出含 `schema_version`

## 3. CanonicalContract

```python
CanonicalContract(
    symbol="2330",
    contract_code="CDF",
    expiry="2026-12",
    multiplier=2000,
    tick=1.0,
    currency="TWD",
)
```

## 4. ExperimentManifest

每次研究/回測輸出：

```json
{
  "experiment_id": "...",
  "created_at": "...",
  "git_commit": "...",
  "data_version": "...",
  "params": {},
  "costs": {},
  "universe": [],
  "schema_version": "1.0"
}
```

建議寫入：

```text
reports/agent_research/<date>_<id>/run.json
```

## 5. Ports

- `BarSource`
- `ContractSource`
- `BrokerPort`
- `RepositoryPort`

adapter 只能透過 ports 進入 domain。

## 6. 現況

- 新增 `src/tw_futures/data_contracts.py`
- 新增 `src/tw_futures/ports.py`
- 新增 `tests/test_contracts.py`
- 既有 engine/models 尚未全面替換，採漸進式

## 7. 下一步

1. 讓 TAIFEX/FinMind adapters 回傳 BarRecord
2. 研究 scripts 寫出 ExperimentManifest
3. dashboard read model 使用 canonical schema
