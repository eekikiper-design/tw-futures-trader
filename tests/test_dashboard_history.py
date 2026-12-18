import csv
import importlib.util
from datetime import date, datetime, timezone
from pathlib import Path


def load_publisher():
    script = Path(__file__).resolve().parents[1] / 'scripts/publish_dashboard_history.py'
    spec = importlib.util.spec_from_file_location('publish_dashboard_history', script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


publish = load_publisher()


def test_snapshot_sorts_buckets_skips_degraded_rows_and_does_not_publish_positions(tmp_path):
    path = tmp_path / 'source.csv'
    keys = 'ts txf_mid txf_code twn_price twn_sym twn_source twn_est usdtwd position'.split()
    with path.open('w', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(keys)
        for stamp, source, estimated, price in [
            ('2026-12-18T17:49:59+08:00', 'mdc', False, 3320),
            ('2026-12-18T09:45:00Z', 'mdc', False, 3319),
            ('2026-12-18T17:50:00', 'yfinance', False, 3319),
            ('2026-12-18T17:51:00', 'mdc', True, 3319),
            ('2026-12-18T17:52:00', 'mdc', False, float('nan')),
        ]:
            writer.writerow([stamp, 39000, 'TXFA7', price, 'TWN.2612', source, estimated, 33, 'do not publish'])
        f.write('2026-12-18T17:53:00,39000,TXFA7,3322,TWN.2612,mdc,False,33,')
    now = datetime.fromisoformat('2026-12-18T17:53:30+08:00')
    result = publish.snapshot(path, now, {date(2026, 12, 18)})
    (bar,) = result['bars']
    assert bar['twn_price'] == 3320
    assert bar['ts'] == '2026-12-18T17:49:59'
    assert datetime.fromtimestamp(bar['time'], timezone.utc).strftime('%H:%M') == '17:45'
    assert result['latest']['ts'].endswith('17:51:00')
    assert result['latest']['twn_est'] is True
    assert 'position' not in result['latest'] and 'position' not in bar
    assert ['12/18 17:50', '12/18 17:52'] in result['gaps']


def test_calendar_friday_night_includes_saturday_morning_but_not_day(tmp_path):
    now = datetime(2026, 12, 19, 10)
    ranges = publish.gap_ranges(set(), now, {date(2026, 12, 18)})
    assert ['12/18 15:00', '12/19 04:59'] in ranges
    assert ['12/18 08:45', '12/18 13:45'] in ranges
    assert max(r[1] for r in ranges) == '12/19 04:59'


def test_atomic_text_replaces_previous_snapshot(tmp_path):
    path = tmp_path / 'snapshot.json'
    publish.atomic_text(path, '{"a":1}')
    publish.atomic_text(path, '{"a":2}')
    assert path.read_text() == '{"a":2}'
    assert list(tmp_path.iterdir()) == [path]
