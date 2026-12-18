import sys
from itertools import product
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from conftest import make_config
from tw_futures import cli
from tw_futures.broker.base import BrokerError
from tw_futures.broker.shioaji import ShioajiSession
from tw_futures.config import Config, ConfigError
from tw_futures.engine import live


FLAG_PAIRS = tuple(product((False, True), repeat=2))
APPROVAL_CASES = tuple(product((False, True), repeat=4))


@pytest.fixture
def sdk(monkeypatch):
    calls = []

    class FakeApi:
        def __init__(self, *, simulation):
            calls.append(("construct", simulation))

        def login(self, **kwargs):
            calls.append(("login", kwargs["force_refresh"]))
            return []

        def activate_ca(self, **kwargs):
            calls.append(("ca", kwargs["ca_path"]))

        def set_on_tick_fop_v1_callback(self, callback):
            pass

        def set_on_bidask_fop_v1_callback(self, callback):
            pass

        def set_order_callback(self, callback):
            pass

        def logout(self):
            calls.append(("logout",))

    monkeypatch.setitem(sys.modules, "shioaji", SimpleNamespace(Shioaji=FakeApi))
    monkeypatch.setenv("SJ_API_KEY", "test-key")
    monkeypatch.setenv("SJ_SEC_KEY", "test-secret")
    monkeypatch.setenv("SJ_CA_PATH", "fake-ca.pfx")
    monkeypatch.setenv("SJ_CA_PASSWD", "fake-ca-password")
    monkeypatch.delenv("ENABLE_LIVE_TRADING", raising=False)
    return calls


@pytest.fixture
def cli_run(monkeypatch, tmp_path, sdk):
    # Exercise the real parser, builder, and session without files, orders, or notifications
    # outside the temporary test config.
    class FakeEngine:
        def __init__(self, config, session, strategy, risk, broker, journal, notifier, **kwargs):
            sdk.append(("engine", type(broker).__name__))

        def run(self, duration):
            pass

    monkeypatch.setattr(cli, "_load_dotenv", lambda: None)
    monkeypatch.setattr(cli, "setup_logging", lambda *a: None)
    monkeypatch.setattr(live, "LiveEngine", FakeEngine)

    def run(*, config=None, command="live", confirm=False, **overrides):
        if config is None:
            config = tmp_path / "trading.yaml"
            config.write_text(yaml.safe_dump({
                "symbols": [{"underlying": "TXF", "instrument": "futures"}],
                "data": {"source": "shioaji"},
                **overrides,
            }), encoding="utf-8")
        options = ["--no-lock", "--no-journal", "--no-notify", "--no-quality-gate"]
        if confirm:
            options.append("--confirm-live")
        return cli.main(["--config", str(config), command, *options])

    return run


@pytest.mark.parametrize("simulation,production", FLAG_PAIRS)
def test_config_validates_exactly_one_shioaji_flag(simulation, production):
    cfg = make_config(
        mode="live", data={"source": "shioaji"},
        shioaji={"simulation": simulation, "production": production},
    )
    assert bool(cfg.validate()) is (simulation == production)


@pytest.mark.parametrize("flag", [None, 0, "false", "typo"])
def test_config_rejects_non_boolean_shioaji_flags(flag):
    with pytest.raises(ConfigError, match=r"shioaji\.simulation"):
        Config.from_dict({"shioaji": {"simulation": flag, "production": True}})


@pytest.mark.parametrize("simulation,production,confirm,enabled", APPROVAL_CASES)
def test_session_checks_modes_and_approvals_before_sdk(
    sdk, monkeypatch, simulation, production, confirm, enabled
):
    monkeypatch.setenv("ENABLE_LIVE_TRADING", "true" if enabled else "false")
    cfg = make_config(mode="live", shioaji={"simulation": simulation, "production": production})

    if simulation != production and (simulation or (confirm and enabled)):
        ShioajiSession(cfg).connect(confirm_live=confirm)
        assert sdk == [("construct", simulation), ("login", True)] + (
            [] if simulation else [("ca", "fake-ca.pfx")]
        )
    else:
        with pytest.raises(BrokerError):
            ShioajiSession(cfg).connect(confirm_live=confirm)
        assert sdk == []


@pytest.mark.parametrize("simulation,production,confirm,enabled", APPROVAL_CASES)
def test_live_cli_checks_modes_and_approvals_before_sdk(
    cli_run, sdk, monkeypatch, capsys, simulation, production, confirm, enabled
):
    monkeypatch.setenv("ENABLE_LIVE_TRADING", "true" if enabled else "false")
    flags = {"simulation": simulation, "production": production}

    if simulation == production:
        with pytest.raises(SystemExit, match="必須恰有一項"):
            cli_run(shioaji=flags, confirm=confirm)
        assert sdk == []
    elif production and not (confirm and enabled):
        assert cli_run(shioaji=flags, confirm=confirm) == 2
        assert "拒絕登入" in capsys.readouterr().err
        assert sdk == []
    else:
        assert cli_run(shioaji=flags, confirm=confirm) == 0
        assert sdk[0:2] == [("construct", simulation), ("login", True)]
        assert ("engine", "ShioajiBroker") in sdk
        output = capsys.readouterr().out
        assert ("Shioaji 模擬環境" in output) is simulation
        assert ("正式環境實盤交易" in output) is production


def test_paper_cli_checks_effective_mode_after_loading(cli_run, sdk, monkeypatch, capsys):
    monkeypatch.setenv("ENABLE_LIVE_TRADING", "true")
    assert cli_run(command="paper", mode="live", shioaji={"simulation": False, "production": True}) == 2
    assert "paper 模式只允許" in capsys.readouterr().err
    assert sdk == []
    assert cli_run(command="paper") == 0
    assert sdk == [("construct", True), ("login", True), ("engine", "PaperBroker"), ("logout",)]


@pytest.mark.parametrize("mode", ["paper", "backtest"])
def test_direct_production_requires_live_mode(mode, sdk, monkeypatch):
    monkeypatch.setenv("ENABLE_LIVE_TRADING", "true")
    cfg = make_config(mode=mode, shioaji={"simulation": False, "production": True})
    with pytest.raises(BrokerError, match="只允許"):
        ShioajiSession(cfg).connect(confirm_live=True)
    assert sdk == []


def test_direct_production_checks_ca_before_sdk(sdk, monkeypatch):
    monkeypatch.setenv("ENABLE_LIVE_TRADING", "true")
    monkeypatch.delenv("SJ_CA_PATH")
    cfg = make_config(mode="live", shioaji={"simulation": False, "production": True})
    with pytest.raises(BrokerError, match="CA 憑證"):
        ShioajiSession(cfg).connect(confirm_live=True)
    assert sdk == []


def test_general_live_rejects_spread_config_before_sdk(cli_run, sdk, monkeypatch):
    monkeypatch.setenv("ENABLE_LIVE_TRADING", "true")
    spread = Path(__file__).resolve().parents[1] / "config" / "spread.yaml"
    with pytest.raises(SystemExit, match="未支援成對 LIVE"):
        cli_run(config=spread, confirm=True)
    with pytest.raises(SystemExit, match="未支援成對 LIVE"):
        cli_run(
            instrument={"leg1": "TXF", "leg2": "MTWN"},
            shioaji={"simulation": False, "production": True}, confirm=True,
        )
    assert sdk == []


def test_general_live_rejects_unknown_strategy_before_sdk(cli_run, sdk, capsys):
    assert cli_run(strategy={"name": "spread"}) == 2
    assert "未知策略" in capsys.readouterr().err
    assert sdk == []
