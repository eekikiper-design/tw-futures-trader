import pytest
from datetime import date

import pandas as pd

from tw_futures.research import (
    LeaderSignal,
    SectorConfig,
    SectorHeat,
    SectorHeatMonitor,
    SectorMember,
    SectorRegistry,
    SectorRotationPolicy,
)


def make_bars(days=40, drift=1.0, volume=1000.0):
    index = pd.bdate_range("2026-01-01", periods=days)
    close = pd.Series([100 + i * drift for i in range(days)], index=index, dtype=float)
    vol = pd.Series([volume + i * 20 for i in range(days)], index=index, dtype=float)
    return pd.DataFrame({"close": close, "volume": vol})


def sector():
    return SectorConfig(
        sector_id="semi",
        name="半導體",
        leaders=["2330", "2454"],
        members=[SectorMember("2330", "台積電"), SectorMember("2454", "聯發科"), SectorMember("2303", "聯電")],
    )


def test_sector_registry_loads_yaml(tmp_path):
    path = tmp_path / "sectors.yaml"
    path.write_text(
        """
sectors:
  semi:
    name: 半導體
    leaders: ["2330"]
    members:
      - {symbol: "2330", name: 台積電}
      - {symbol: "2454", name: 聯發科}
""",
        encoding="utf-8",
    )
    registry = SectorRegistry.load(path)
    assert registry.get("semi").name == "半導體"
    assert registry.get("semi").symbols == ["2330", "2454"]


def test_sector_heat_inflow_and_leaders():
    bars = {"2330": make_bars(), "2454": make_bars(drift=0.8), "2303": make_bars(drift=0.6)}
    monitor = SectorHeatMonitor(SectorRegistry([sector()]), bars, market=make_bars(drift=0.2)["close"])
    heat = monitor.compute(date(2026, 2, 25))[0]
    assert heat.status == "inflow"
    assert heat.confirmed_inflow is True
    assert heat.leaders[0].symbol == "2330"
    assert heat.coverage == 3


def test_sector_heat_outflow():
    bars = {"2330": make_bars(drift=-1.0), "2454": make_bars(drift=-0.8), "2303": make_bars(drift=-0.6)}
    monitor = SectorHeatMonitor(SectorRegistry([sector()]), bars, market=make_bars(drift=0.0)["close"])
    heat = monitor.compute(date(2026, 2, 25))[0]
    assert heat.status == "outflow"
    assert heat.confirmed_inflow is False


def test_sector_heat_insufficient_with_one_member():
    bars = {"2330": make_bars()}
    monitor = SectorHeatMonitor(SectorRegistry([sector()]), bars)
    heat = monitor.compute(date(2026, 2, 25))[0]
    assert heat.status == "insufficient"
    assert heat.coverage == 1


def test_rotation_policy_caps_and_dedupes():
    heat = SectorHeat(
        sector_id="semi", name="半導體", as_of=date(2026, 2, 25), status="inflow",
        score=1.0, ret5=0.05, ret20=0.1, volume_ratio=1.2, breadth=1.0,
        relative_strength=0.02, coverage=3, members=3, confirmed_inflow=True,
        leaders=[
            LeaderSignal("2330", "台積電", 0.1, 1.2, True, 0.1),
            LeaderSignal("2454", "聯發科", 0.08, 1.1, True, 0.08),
        ],
    )
    policy = SectorRotationPolicy(max_total=1, max_per_sector=1)
    selected = policy.select([heat])
    assert [item.symbol for item in selected] == ["2330"]
    assert policy.select([heat], market_regime="risk_off") == []


def test_institutional_flow_mode_uses_20d_net_value():
    bars = {"2330": make_bars(), "2454": make_bars(drift=0.8), "2303": make_bars(drift=0.6)}
    index = next(iter(bars.values())).index
    positive = pd.Series(100_000_000.0, index=index[-25:])
    monitor = SectorHeatMonitor(
        SectorRegistry([sector()]),
        bars,
        market=make_bars(drift=0.2)["close"],
        institutional={"semi": positive},
        flow_mode="institutional",
        institutional_lookback=20,
    )
    heat = monitor.compute(date(2026, 2, 25))[0]
    assert heat.status == "inflow"
    assert heat.institutional_flow_20d == pytest.approx(2_000_000_000.0)
    assert heat.institutional_score is not None

    negative = pd.Series(-100_000_000.0, index=index[-25:])
    monitor = SectorHeatMonitor(
        SectorRegistry([sector()]),
        bars,
        institutional={"semi": negative},
        flow_mode="institutional",
        institutional_lookback=20,
    )
    heat = monitor.compute(date(2026, 2, 25))[0]
    assert heat.status == "outflow"
