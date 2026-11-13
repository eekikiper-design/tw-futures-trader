from datetime import datetime

import pandas as pd
import pytest

from tw_futures.attribution import (
    enrich_trades,
    load_trades,
    session_bucket,
    summarize,
)
from tw_futures.constants import TAIPEI


def _trade(side, entry, exit_, entry_price, exit_price, reason="stop"):
    return {
        "symbol": "2330",
        "side": side,
        "qty": 1,
        "entry_ts": entry,
        "entry_price": entry_price,
        "exit_ts": exit_,
        "exit_price": exit_price,
        "gross_pnl": 0.0,
        "fees": 0.0,
        "net_pnl": exit_price - entry_price if side == "buy" else entry_price - exit_price,
        "exit_reason": reason,
        "holding_minutes": 10.0,
    }


def test_session_bucket_boundaries():
    assert session_bucket(datetime(2026, 1, 5, 8, 45, tzinfo=TAIPEI)) == "open_1h"
    assert session_bucket(datetime(2026, 1, 5, 9, 44, tzinfo=TAIPEI)) == "open_1h"
    assert session_bucket(datetime(2026, 1, 5, 9, 45, tzinfo=TAIPEI)) == "morning"
    assert session_bucket(datetime(2026, 1, 5, 11, 0, tzinfo=TAIPEI)) == "midday"
    assert session_bucket(datetime(2026, 1, 5, 12, 0, tzinfo=TAIPEI)) == "close"
    assert session_bucket(datetime(2026, 1, 5, 13, 45, tzinfo=TAIPEI)) == "close"


def test_summarize_basic_metrics():
    frame = pd.DataFrame(
        [
            {"net_pnl": 100.0, "gross_pnl": 110.0, "fees": 10.0, "holding_minutes": 10},
            {"net_pnl": -50.0, "gross_pnl": -40.0, "fees": 10.0, "holding_minutes": 20},
            {"net_pnl": 100.0, "gross_pnl": 110.0, "fees": 10.0, "holding_minutes": 30},
            {"net_pnl": -200.0, "gross_pnl": -190.0, "fees": 10.0, "holding_minutes": 40},
        ]
    )
    result = summarize(frame)
    assert result["count"] == 4
    assert result["wins"] == 2
    assert result["win_rate"] == pytest.approx(0.5)
    assert result["net_pnl"] == pytest.approx(-50.0)
    assert result["expectancy"] == pytest.approx(-12.5)
    assert result["profit_factor"] == pytest.approx(200 / 250)
    assert result["rr_realized"] == pytest.approx(100 / 125)
    assert result["avg_holding_minutes"] == pytest.approx(25.0)


def test_enrich_trades_mae_mfe(tmp_path):
    bars_dir = tmp_path / "bars"
    bars_dir.mkdir()
    rows = []
    for minute in range(0, 31):
        ts = datetime(2026, 1, 5, 9, 0, tzinfo=TAIPEI) + pd.Timedelta(minutes=minute)
        rows.append(
            {
                "ts": ts.isoformat(),
                "open": 100.0,
                "high": 101.5 if minute == 5 else 100.5,
                "low": 99.5 if minute == 3 else 99.8,
                "close": 100.0,
                "volume": 10,
            }
        )
    pd.DataFrame(rows).to_csv(bars_dir / "2330.csv", index=False)

    trades = pd.DataFrame(
        [
            _trade(
                "buy",
                datetime(2026, 1, 5, 9, 0, tzinfo=TAIPEI),
                datetime(2026, 1, 5, 9, 10, tzinfo=TAIPEI),
                100.0,
                101.0,
                reason="take_profit",
            )
        ]
    )
    trades["bucket"] = trades["entry_ts"].apply(session_bucket)
    enriched = enrich_trades(trades, data_dir=bars_dir)
    row = enriched.iloc[0]
    assert row["mae_points"] == pytest.approx(0.5)
    assert row["mfe_points"] == pytest.approx(1.5)
    assert row["mae_atr"] > 0
    assert row["mfe_atr"] > 0


def test_stopped_then_reversed(tmp_path):
    bars_dir = tmp_path / "bars"
    bars_dir.mkdir()
    rows = []
    for minute in range(0, 21):
        ts = datetime(2026, 1, 5, 9, 0, tzinfo=TAIPEI) + pd.Timedelta(minutes=minute)
        rows.append(
            {
                "ts": ts.isoformat(),
                "open": 100.0,
                "high": 101.0 if minute >= 12 else 100.5,
                "low": 99.0,
                "close": 100.0,
                "volume": 10,
            }
        )
    pd.DataFrame(rows).to_csv(bars_dir / "2330.csv", index=False)

    trades = pd.DataFrame(
        [
            _trade(
                "buy",
                datetime(2026, 1, 5, 9, 0, tzinfo=TAIPEI),
                datetime(2026, 1, 5, 9, 5, tzinfo=TAIPEI),
                100.0,
                99.0,
                reason="stop",
            )
        ]
    )
    trades["bucket"] = trades["entry_ts"].apply(session_bucket)
    enriched = enrich_trades(trades, data_dir=bars_dir)
    assert bool(enriched.iloc[0]["stopped_then_reversed"]) is True


def test_load_trades_parses_timezone(tmp_path):
    path = tmp_path / "trades.csv"
    pd.DataFrame(
        [
            {
                "symbol": "2330",
                "side": "buy",
                "qty": 1,
                "entry_ts": "2026-01-05T09:00:00+08:00",
                "entry_price": 100.0,
                "exit_ts": "2026-01-05T09:10:00+08:00",
                "exit_price": 101.0,
                "gross_pnl": 100.0,
                "fees": 10.0,
                "net_pnl": 90.0,
                "exit_reason": "take_profit",
                "holding_minutes": 10,
            }
        ]
    ).to_csv(path, index=False)
    frame = load_trades(path)
    assert str(frame.iloc[0]["entry_ts"].tz) == "Asia/Taipei"
    assert frame.iloc[0]["bucket"] == "open_1h"
