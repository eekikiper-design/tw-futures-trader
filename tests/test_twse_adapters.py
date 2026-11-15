import json
from datetime import date
from pathlib import Path

import pytest

from tw_futures.intel.twse import (
    TwseApiError,
    aggregate_sector_flow,
    parse_holidays,
    parse_institutional,
    parse_sector_indices,
)
from tw_futures.research import SectorConfig, SectorMember

FIXTURES = Path(__file__).parent / "fixtures"


def test_parse_sector_indices_by_field_name():
    payload = json.loads((FIXTURES / "twse_sector_ind.json").read_text(encoding="utf-8"))
    quotes = parse_sector_indices(payload, date(2026, 7, 30))
    by_name = {q.name: q for q in quotes}
    assert by_name["半導體類指數"].close == pytest.approx(1361.31)
    assert by_name["半導體類指數"].change_pct == pytest.approx(0.25)
    assert by_name["金融保險類指數"].change == pytest.approx(45.62)


def test_parse_institutional_and_filter_non_stock_codes():
    payload = json.loads((FIXTURES / "twse_t86.json").read_text(encoding="utf-8"))
    flows = parse_institutional(payload, date(2026, 7, 30))
    by_symbol = {f.symbol: f for f in flows}
    assert "9999" in by_symbol  # 4-digit code still passes parser; sector aggregation filters
    assert by_symbol["2330"].foreign_net_shares == pytest.approx(1_000_000)
    assert by_symbol["2330"].trust_net_shares == pytest.approx(-200_000)
    assert by_symbol["2330"].total_net_shares == pytest.approx(850_000)


def test_aggregate_sector_flow():
    payload = json.loads((FIXTURES / "twse_t86.json").read_text(encoding="utf-8"))
    flows = parse_institutional(payload, date(2026, 7, 30))
    sector = SectorConfig(
        sector_id="semiconductor",
        name="半導體",
        leaders=["2330", "2454"],
        members=[SectorMember("2330", "台積電"), SectorMember("2454", "聯發科"), SectorMember("2303", "聯電")],
    )
    flow = aggregate_sector_flow(sector, flows, closes={"2330": 1000.0, "2454": 1200.0, "2303": 50.0})
    assert flow.coverage == 3
    assert flow.total_net_shares == pytest.approx(850_000 + 550_000 - 270_000)
    assert flow.foreign_net_shares == pytest.approx(1_000_000 + 500_000 - 300_000)
    assert flow.net_value == pytest.approx(850_000 * 1000 + 550_000 * 1200 - 270_000 * 50)


def test_missing_t86_fields_raises():
    with pytest.raises(TwseApiError):
        parse_institutional({"stat": "OK", "fields": ["證券代號"], "data": [["2330"]]}, date(2026, 7, 30))


def test_parse_holidays_roc_dates():
    payload = json.loads((FIXTURES / "twse_holiday.json").read_text(encoding="utf-8"))
    entries = parse_holidays(payload)
    assert entries[0].date == date(2027, 1, 1)
    assert entries[1].date == date(2027, 1, 4)
    assert "開國" in entries[0].name
