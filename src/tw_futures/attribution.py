"""交易歸因分析（Phase 0）。

輸入：回測輸出的 trades.csv
輸出：
- 時段勝率 / 期望值（開盤 1h、早盤、盤中、收盤前）
- 出場原因分佈
- 趨勢 regime（用前一交易日日線 SMA20/SMA60 判斷，避免 lookahead）
- MAE / MFE（用 1 分 K 路徑 + 5 分 ATR 標準化）
- 停損後回到進場價的比例（stop-hunt proxy）
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Dict, Iterable, Optional

import numpy as np
import pandas as pd

from .constants import TAIPEI

BUCKETS = (
    ("open_1h", "開盤 1h（08:45–09:45）"),
    ("morning", "早盤（09:45–11:00）"),
    ("midday", "盤中（11:00–12:00）"),
    ("close", "收盤前（12:00–13:30）"),
    ("outside", "時段外"),
)


def session_bucket(ts: Any) -> str:
    """把進場時間分到研究用的時段。"""
    if ts is None or (isinstance(ts, float) and math.isnan(ts)):
        return "unknown"
    ts = pd.Timestamp(ts)
    if ts.tzinfo is not None:
        ts = ts.tz_convert(TAIPEI)
    minutes = ts.hour * 60 + ts.minute
    if 8 * 60 + 45 <= minutes < 9 * 60 + 45:
        return "open_1h"
    if 9 * 60 + 45 <= minutes < 11 * 60:
        return "morning"
    if 11 * 60 <= minutes < 12 * 60:
        return "midday"
    if 12 * 60 <= minutes <= 13 * 60 + 45:
        return "close"
    return "outside"


def _clean_float(value: Any) -> Any:
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating,)):
        value = float(value)
    if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
        return None
    return value


def _max_consecutive_losses(net: pd.Series) -> int:
    longest = current = 0
    for value in net:
        if value < 0:
            current += 1
            longest = max(longest, current)
        else:
            current = 0
    return longest


def summarize(trades: pd.DataFrame) -> Dict[str, Any]:
    if trades is None or trades.empty:
        return {"count": 0}

    net = trades["net_pnl"].astype(float)
    wins = net[net > 0]
    losses = net[net < 0]
    gross_profit = float(wins.sum())
    gross_loss = float(losses.sum())
    profit_factor = gross_profit / abs(gross_loss) if gross_loss < 0 else None
    avg_win = float(wins.mean()) if len(wins) else 0.0
    avg_loss = float(losses.mean()) if len(losses) else 0.0
    rr_realized = avg_win / abs(avg_loss) if avg_loss < 0 else None

    return {
        "count": int(len(trades)),
        "wins": int(len(wins)),
        "losses": int(len(losses)),
        "win_rate": float(len(wins) / len(trades)),
        "net_pnl": float(net.sum()),
        "gross_pnl": float(trades["gross_pnl"].sum()),
        "fees": float(trades["fees"].sum()),
        "expectancy": float(net.mean()),
        "profit_factor": profit_factor,
        "avg_win": avg_win,
        "avg_loss": avg_loss,
        "rr_realized": rr_realized,
        "avg_holding_minutes": float(trades["holding_minutes"].mean()),
        "max_consecutive_losses": _max_consecutive_losses(net),
        "stopped_then_reversed_rate": _rate(trades, "stopped_then_reversed"),
        "mae_atr_mean": _mean(trades, "mae_atr"),
        "mfe_atr_mean": _mean(trades, "mfe_atr"),
    }


def _rate(trades: pd.DataFrame, column: str) -> Optional[float]:
    if column not in trades or trades[column].dropna().empty:
        return None
    values = trades[column].dropna().astype(bool)
    return float(values.mean()) if len(values) else None


def _mean(trades: pd.DataFrame, column: str) -> Optional[float]:
    if column not in trades or trades[column].dropna().empty:
        return None
    return float(trades[column].dropna().astype(float).mean())


def _group_summary(trades: pd.DataFrame, column: str) -> Dict[str, Any]:
    if trades is None or trades.empty or column not in trades:
        return {}
    result: Dict[str, Any] = {}
    keys: Iterable[Any]
    if column == "bucket":
        keys = [key for key, _ in BUCKETS] + ["unknown"]
    else:
        keys = sorted(trades[column].dropna().astype(str).unique().tolist())
    for key in keys:
        subset = trades[trades[column].astype(str) == str(key)]
        if len(subset):
            result[str(key)] = summarize(subset)
    return result


# ---------------------------------------------------------------------------
# 路徑 / 趨勢 enrich
# ---------------------------------------------------------------------------
def _load_bars(data_dir: Path, symbol: str) -> Optional[pd.DataFrame]:
    path = data_dir / f"{symbol}.csv"
    if not path.exists():
        return None
    frame = pd.read_csv(path)
    if "ts" not in frame or frame.empty:
        return None
    frame["ts"] = pd.to_datetime(frame["ts"], utc=True).dt.tz_convert(TAIPEI)
    frame = frame.set_index("ts").sort_index()
    for column in ("open", "high", "low", "close", "volume"):
        if column not in frame:
            return None
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
    return frame.dropna(subset=["high", "low", "close"])


def _day_bars(bars: pd.DataFrame) -> pd.DataFrame:
    minutes = bars.index.hour * 60 + bars.index.minute
    day = bars[(minutes >= 8 * 60 + 45) & (minutes <= 13 * 60 + 45)].copy()
    return day


def _atr_5m(day: pd.DataFrame) -> pd.Series:
    bars5 = day.resample("5min").agg(
        {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}
    ).dropna(subset=["close"])
    prev_close = bars5["close"].shift(1)
    tr = pd.concat(
        [
            bars5["high"] - bars5["low"],
            (bars5["high"] - prev_close).abs(),
            (bars5["low"] - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    return tr.rolling(14, min_periods=5).mean()


def _daily_trend(day: pd.DataFrame) -> Dict[Any, str]:
    daily = day.resample("D").agg(
        {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}
    )
    daily = daily[daily["volume"] > 0].dropna(subset=["close"])
    if len(daily) < 60:
        return {}
    daily["sma20"] = daily["close"].rolling(20).mean()
    daily["sma60"] = daily["close"].rolling(60).mean()
    trend = np.select(
        [
            (daily["close"] > daily["sma20"]) & (daily["sma20"] > daily["sma60"]),
            (daily["close"] < daily["sma20"]) & (daily["sma20"] < daily["sma60"]),
        ],
        ["up", "down"],
        default="range",
    )
    daily["trend"] = trend
    # 用前一交易日的趨勢，避免當日 lookahead
    previous = daily["trend"].shift(1)
    result: Dict[Any, str] = {}
    for idx, value in previous.items():
        if isinstance(value, str):
            result[idx.date()] = value
    return result


def _enrich_symbol(
    trades: pd.DataFrame,
    bars: pd.DataFrame,
    reversal_bars: int,
) -> pd.DataFrame:
    day = _day_bars(bars)
    if day.empty:
        return trades
    atr = _atr_5m(day)
    bars5 = day.resample("5min").agg(
        {"open": "first", "high": "max", "low": "min", "close": "last"}
    ).dropna(subset=["close"])
    trend_by_date = _daily_trend(day)

    rows = []
    for _, trade in trades.iterrows():
        entry_ts = pd.Timestamp(trade["entry_ts"])
        exit_ts = pd.Timestamp(trade["exit_ts"])
        window = day[(day.index >= entry_ts) & (day.index <= exit_ts)]
        row = trade.to_dict()
        row["trend_regime"] = trend_by_date.get(entry_ts.date(), "unknown")

        if window.empty:
            row["mae_points"] = np.nan
            row["mfe_points"] = np.nan
            row["mae_atr"] = np.nan
            row["mfe_atr"] = np.nan
        else:
            entry = float(trade["entry_price"])
            if str(trade["side"]) == "buy":
                adverse = max(0.0, entry - float(window["low"].min()))
                favorable = max(0.0, float(window["high"].max()) - entry)
            else:
                adverse = max(0.0, float(window["high"].max()) - entry)
                favorable = max(0.0, entry - float(window["low"].min()))
            atr_value = atr.asof(entry_ts)
            if atr_value is None or not np.isfinite(atr_value) or atr_value <= 0:
                prior = day[day.index <= entry_ts].tail(14)
                if not prior.empty:
                    atr_value = float((prior["high"] - prior["low"]).mean())
            row["mae_points"] = adverse
            row["mfe_points"] = favorable
            row["mae_atr"] = adverse / atr_value if atr_value and atr_value > 0 else np.nan
            row["mfe_atr"] = favorable / atr_value if atr_value and atr_value > 0 else np.nan

        # stop-hunt proxy：停損後 N 根 5 分 K 內是否回到進場價
        reason = str(trade.get("exit_reason", ""))
        row["stopped_then_reversed"] = np.nan
        if reason.startswith("stop"):
            after = bars5[bars5.index > exit_ts].head(reversal_bars)
            if not after.empty:
                entry = float(trade["entry_price"])
                if str(trade["side"]) == "buy":
                    reversed_ = bool(after["high"].max() >= entry)
                else:
                    reversed_ = bool(after["low"].min() <= entry)
                row["stopped_then_reversed"] = reversed_
        rows.append(row)

    return pd.DataFrame(rows)


def load_trades(path: str | Path) -> pd.DataFrame:
    trades = pd.read_csv(path)
    for column in ("entry_ts", "exit_ts"):
        trades[column] = pd.to_datetime(trades[column], utc=True).dt.tz_convert(TAIPEI)
    trades["bucket"] = trades["entry_ts"].apply(session_bucket)
    return trades


def enrich_trades(
    trades: pd.DataFrame,
    data_dir: str | Path = "data/bars",
    reversal_bars: int = 6,
) -> pd.DataFrame:
    data_dir = Path(data_dir)
    frames = []
    for symbol, subset in trades.groupby("symbol"):
        bars = _load_bars(data_dir, str(symbol))
        if bars is None:
            subset = subset.copy()
            subset["trend_regime"] = "unknown"
            frames.append(subset)
            continue
        frames.append(_enrich_symbol(subset.copy(), bars, reversal_bars))
    if not frames:
        return trades.copy()
    return pd.concat(frames, ignore_index=True)


def analyze_trades(
    trades: pd.DataFrame,
    data_dir: str | Path = "data/bars",
    reversal_bars: int = 6,
) -> Dict[str, Any]:
    enriched = enrich_trades(trades, data_dir=data_dir, reversal_bars=reversal_bars)
    return {
        "overall": summarize(enriched),
        "by_bucket": _group_summary(enriched, "bucket"),
        "by_exit_reason": _group_summary(enriched, "exit_reason"),
        "by_side": _group_summary(enriched, "side"),
        "by_trend_regime": _group_summary(enriched, "trend_regime"),
        "trades": enriched,
    }


def format_report(result: Dict[str, Any]) -> str:
    lines = []

    def line_summary(label: str, summary: Dict[str, Any]) -> str:
        if not summary or summary.get("count", 0) == 0:
            return f"{label:<32} 0 筆"
        pf = summary.get("profit_factor")
        rr = summary.get("rr_realized")
        return (
            f"{label:<32} {summary['count']:>4} 筆  "
            f"勝率 {summary['win_rate']:>6.1%}  "
            f"淨 {summary['net_pnl']:>12,.0f}  "
            f"期望 {summary['expectancy']:>10,.0f}  "
            f"PF {pf if pf is not None else float('nan'):>5.2f}  "
            f"RR {rr if rr is not None else float('nan'):>5.2f}"
        )

    overall = result["overall"]
    lines.append("交易歸因分析")
    lines.append("=" * 96)
    lines.append(line_summary("全部", overall))
    lines.append("")
    lines.append("依進場時段")
    lines.append("-" * 96)
    for key, label in BUCKETS:
        if key in result["by_bucket"]:
            lines.append(line_summary(label, result["by_bucket"][key]))
    lines.append("")
    lines.append("依出場原因")
    lines.append("-" * 96)
    for key, summary in sorted(result["by_exit_reason"].items()):
        lines.append(line_summary(key, summary))
    lines.append("")
    if result.get("by_trend_regime"):
        lines.append("依趨勢 regime（前一交易日）")
        lines.append("-" * 96)
        for key, summary in result["by_trend_regime"].items():
            lines.append(line_summary(key, summary))
        lines.append("")

    mae = overall.get("mae_atr_mean")
    mfe = overall.get("mfe_atr_mean")
    reversal = overall.get("stopped_then_reversed_rate")
    lines.append("路徑 / 停損")
    lines.append("-" * 96)
    lines.append(
        f"平均 MAE: {mae if mae is not None else float('nan'):.2f} ATR ｜ "
        f"平均 MFE: {mfe if mfe is not None else float('nan'):.2f} ATR ｜ "
        f"停損後回到進場價: "
        f"{reversal if reversal is not None else float('nan'):.1%}"
    )
    return "\n".join(lines)


def _jsonable(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating,)):
        value = float(value)
    if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
        return None
    if isinstance(value, pd.Timestamp):
        return value.isoformat()
    return value


def save_result(result: Dict[str, Any], output_dir: str | Path) -> Dict[str, str]:
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    trades = result["trades"]
    trades_path = output_dir / "trades_enriched.csv"
    trades.to_csv(trades_path, index=False, encoding="utf-8")

    summary = {key: value for key, value in result.items() if key != "trades"}
    json_path = output_dir / "attribution.json"
    json_path.write_text(
        json.dumps(_jsonable(summary), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    report_path = output_dir / "report.txt"
    report_path.write_text(format_report(result), encoding="utf-8")
    return {
        "trades": str(trades_path),
        "json": str(json_path),
        "report": str(report_path),
    }
