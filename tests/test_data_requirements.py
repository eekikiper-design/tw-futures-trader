from tw_futures.data.requirements import (
    ALL_SPECS,
    CAPABILITIES,
    DataKind,
    Feature,
    check_requirement,
    specs_for_strategy,
)
from tw_futures.strategy import STRATEGIES


def test_all_implemented_strategies_have_specs():
    for name in STRATEGIES:
        spec = specs_for_strategy(name)
        assert spec.implemented is True
        assert spec.requirement.data_kinds


def test_csv_cannot_support_tick_or_depth_features():
    spec = specs_for_strategy("footprint_order_flow")
    check = check_requirement(spec, "csv", implemented_features=[])
    assert check.ok is False
    assert DataKind.TICKS in check.missing_kinds
    assert DataKind.DEPTH in check.missing_kinds


def test_shioaji_supports_bars_ticks_quotes():
    capabilities = CAPABILITIES["shioaji"]
    assert {DataKind.BARS, DataKind.TICKS, DataKind.QUOTES} <= capabilities


def test_implemented_strategy_features_are_declared():
    spec = specs_for_strategy("pbd_inspired")
    assert Feature.VOLUME_PROFILE in spec.requirement.features
    assert 15 in spec.requirement.timeframes
