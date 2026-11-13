# MonitorSnapshotBuilder / SnapshotRepository

> 日期：2026-11-13 ｜ 版本：0.24.0

## 目的

讓 dashboard 不再直接依賴 SQLite schema / status.json 細節：

```text
DashboardServer → SnapshotRepository → MonitorSnapshotBuilder → DTO
```

## 責任

### SnapshotRepository

- `runs()`：最近 100 個 run 摘要
- `run(run_id)`：run config / equity / trades / decisions / orders / fills / research / metrics
- `quality(limit)`：最近資料品質檢查
- `reports(limit)` / `report(id)`：日報
- `status()`：讀 `status.json`，計算 `age_seconds` / `stale`
- `logs(lines)`：最近 log

所有查詢都是唯讀；DB 不存在時回傳空 DTO，不拋錯。

### MonitorSnapshotBuilder

- 固定 response schema（`schema_version: 1`）
- `run.config_json` → dict
- equity drawdown / metrics
- research payload 解析
- 空資料 / 損壞 JSON 的 fallback

## API 相容性

Response 保留原有 key，額外加入：

```json
{"schema_version": 1}
```

Dashboard JS 不需要改；既有測試全部通過。

## Dashboard 重構

`dashboard.py` 從 287 行查詢/格式化降到只做：

```python
def api_runs(self):
    return self.snapshots.runs()
```

不再有：

- `sqlite3.connect`
- SQL
- `_row_to_dict`
- `_compute_metrics`

## 驗證

- 118 項測試通過
- `test_dashboard.py` 的 API shape / status / quality / report 全部不變
- 新增 `test_snapshot_repository.py`：runs/run/quality/reports/status/logs/missing DB

## 還沒做

- `MonitorSnapshotBuilder` 尚未接管 `LiveEngine._write_status`
- position / quality / feature snapshot 尚未合併成單一 live snapshot
- API schema version 尚未做向後相容策略
- dashboard E2E（Playwright）尚未加入
