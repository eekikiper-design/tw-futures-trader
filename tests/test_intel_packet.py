from datetime import date, datetime, time, timedelta

import pytest

from tw_futures.constants import TAIPEI
from tw_futures.intel import DecisionPacketBuilder, load_packet, validate_packet, write_packet
from tw_futures.research import LeaderSignal, SectorHeat


def heat():
    return SectorHeat(
        sector_id="semi",
        name="半導體",
        as_of=date(2026, 11, 12),
        status="inflow",
        score=0.8,
        ret5=0.03,
        ret20=0.1,
        volume_ratio=1.5,
        breadth=0.8,
        relative_strength=0.04,
        coverage=3,
        members=3,
        inflow_days=3,
        confirmed_inflow=True,
        leaders=[
            LeaderSignal("2330", "台積電", 0.12, 1.4, True, 0.1),
            LeaderSignal("2454", "聯發科", 0.08, 1.2, True, 0.06),
        ],
    )


def test_build_and_validate_packet():
    h = heat()
    packet = DecisionPacketBuilder().build(
        as_of=date(2026, 11, 12),
        heats=[h],
        selected=[h.leaders[0]],
        risk={"max_total_positions": 3, "max_per_sector": 1},
    )
    assert packet["schema_version"] == 1
    assert packet["news_available"] is False
    assert packet["candidates"][0]["symbol"] == "2330"
    assert validate_packet(packet) == []


def test_packet_write_load_and_expiry(tmp_path):
    h = heat()
    packet = DecisionPacketBuilder().build(
        as_of=date(2026, 11, 12),
        heats=[h],
        selected=[h.leaders[0]],
        risk={"max_total_positions": 3},
    )
    path = write_packet(packet, tmp_path / "packet.json")
    loaded = load_packet(path)
    assert loaded["candidates"][0]["sector"] == "semi"

    expired = dict(packet)
    expired["expires_at"] = (
        datetime(2026, 11, 12, 13, 30, tzinfo=TAIPEI) - timedelta(minutes=1)
    ).isoformat()
    errors = validate_packet(
        expired, now=datetime(2026, 11, 12, 13, 30, tzinfo=TAIPEI)
    )
    assert "packet expired" in errors
