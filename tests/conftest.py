"""共用測試工具。"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for _p in (str(ROOT), str(ROOT / "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from datetime import date
from typing import Any, Dict, List

import pandas as pd
import pytest

from tw_futures.config import Config
from tw_futures.constants import TAIPEI


def make_config(**overrides: Any) -> Config:
    raw: Dict[str, Any] = {
        "mode": "backtest",
        "symbols": [
            {
                "underlying": "2330",
                "product": "QFF",
                "name": "小型台積電期貨",
                "multiplier": 100,
                "margin_rate": 0.135,
                "base_price": 1500.0,
            }
        ],
        "data": {
            "source": "synthetic",
            "synthetic": {
                "seed": 7,
                "base_price": 1500.0,
                "daily_vol": 0.02,
                "drift": 0.0,
                "mean_reversion": 0.00003,
            },
        },
        "strategy": {
            "name": "ma_cross",
            "params": {"fast": 5, "slow": 15, "atr_period": 10, "min_bars": 20},
        },
        "risk": {
            "equity": 1_000_000,
            "risk_per_trade_pct": 0.02,
            "max_position_contracts": 2,
            "max_daily_loss_pct": 0.05,
            "max_margin_usage_pct": 0.5,
            "session_start": "08:50",
            "session_end": "13:30",
        },
        "costs": {"fee_per_contract": 40, "tax_rate": 0.00002, "slippage_ticks": 1},
        "execution": {"bar_interval_min": 5, "order_timeout_sec": 5},
        "shioaji": {"simulation": True, "production": False},
    }
    raw.update(overrides)
    return Config.from_dict(raw)


def bars_frame(rows: List[Dict[str, Any]]) -> pd.DataFrame:
    """rows: [{'ts': '2026-01-05 08:46', 'open':..., ...}]"""
    frame = pd.DataFrame(rows)
    frame["ts"] = pd.to_datetime(frame["ts"]).dt.tz_localize(TAIPEI)
    return frame.set_index("ts")[["open", "high", "low", "close", "volume"]]


@pytest.fixture
def config() -> Config:
    return make_config()
