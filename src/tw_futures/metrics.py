"""績效指標計算。"""

from __future__ import annotations

import math
from collections import Counter
from typing import Any, Dict, List

import numpy as np
import pandas as pd

from .models import TradeRecord


def _safe_div(a: float, b: float) -> float:
    return a / b if b not in (0, 0.0) else float("nan")


def compute_metrics(
    equity_curve: pd.DataFrame,
    trades: List[TradeRecord],
    initial_equity: float,
) -> Dict[str, Any]:
    if equity_curve is None or equity_curve.empty:
        return {"trades": 0, "total_return": 0.0, "final_equity": initial_equity}

    equity = equity_curve["equity"].astype(float)
    final_equity = float(equity.iloc[-1])
    total_return = final_equity / initial_equity - 1.0 if initial_equity else 0.0

    # 以「日」為單位計算年化與風險指標
    dates = pd.Series(equity.index.date, index=equity.index)
    daily = equity.groupby(dates).last()
    n_days = len(daily)
    daily_returns = daily.pct_change().dropna()
    ann_return = (
        (1.0 + total_return) ** (252.0 / n_days) - 1.0
        if n_days > 0 and total_return > -1
        else float("nan")
    )

    mean_r = float(daily_returns.mean()) if len(daily_returns) else 0.0
    std_r = float(daily_returns.std(ddof=1)) if len(daily_returns) > 1 else 0.0
    sharpe = mean_r / std_r * math.sqrt(252) if std_r > 1e-12 else 0.0

    downside = daily_returns[daily_returns < 0]
    downside_std = float(downside.std(ddof=1)) if len(downside) > 1 else 0.0
    sortino = mean_r / downside_std * math.sqrt(252) if downside_std > 1e-12 else 0.0

    running_max = equity.cummax()
    drawdown = equity / running_max - 1.0
    max_drawdown = float(drawdown.min())
    calmar = ann_return / abs(max_drawdown) if max_drawdown < -1e-12 else float("nan")

    pnls = [t.net_pnl for t in trades]
    wins = [p for p in pnls if p > 0]
    losses = [p for p in pnls if p < 0]
    gross_profit = float(sum(wins))
    gross_loss = float(sum(losses))
    profit_factor = gross_profit / abs(gross_loss) if gross_loss < 0 else (
        float("inf") if gross_profit > 0 else 0.0
    )

    # 最大連續虧損次數
    max_consec_loss = 0
    current = 0
    for pnl in pnls:
        if pnl < 0:
            current += 1
            max_consec_loss = max(max_consec_loss, current)
        else:
            current = 0

    total_fees = float(sum(t.fees for t in trades))
    holding = [t.holding_minutes for t in trades]

    return {
        "initial_equity": round(float(initial_equity), 2),
        "final_equity": round(final_equity, 2),
        "total_return": round(total_return, 6),
        "annualized_return": round(ann_return, 6) if not math.isnan(ann_return) else None,
        "sharpe": round(sharpe, 4),
        "sortino": round(sortino, 4),
        "max_drawdown": round(max_drawdown, 6),
        "calmar": round(calmar, 4) if not math.isnan(calmar) else None,
        "trading_days": int(n_days),
        "trades": len(trades),
        "win_rate": round(len(wins) / len(pnls), 4) if pnls else 0.0,
        "profit_factor": round(profit_factor, 4) if math.isfinite(profit_factor) else None,
        "avg_win": round(float(np.mean(wins)), 2) if wins else 0.0,
        "avg_loss": round(float(np.mean(losses)), 2) if losses else 0.0,
        "expectancy": round(float(np.mean(pnls)), 2) if pnls else 0.0,
        "largest_win": round(max(pnls), 2) if pnls else 0.0,
        "largest_loss": round(min(pnls), 2) if pnls else 0.0,
        "max_consecutive_losses": int(max_consec_loss),
        "total_fees": round(total_fees, 2),
        "avg_holding_minutes": round(float(np.mean(holding)), 1) if holding else 0.0,
        "max_margin_used": round(float(equity_curve["margin_used"].max()), 2),
    }


def format_summary(metrics: Dict[str, Any]) -> str:
    def pct(value: Any) -> str:
        if value is None:
            return "n/a"
        try:
            return f"{float(value):.2%}"
        except (TypeError, ValueError):
            return str(value)

    def num(value: Any) -> str:
        if value is None:
            return "n/a"
        try:
            return f"{float(value):,.2f}"
        except (TypeError, ValueError):
            return str(value)

    lines = [
        "=" * 62,
        "  回測績效摘要",
        "=" * 62,
        f"  期末權益        : {num(metrics['final_equity'])}",
        f"  總報酬率        : {pct(metrics['total_return'])}",
        f"  年化報酬率      : {pct(metrics.get('annualized_return'))}",
        f"  最大回撤        : {pct(metrics['max_drawdown'])}",
        f"  夏普比率        : {num(metrics['sharpe'])}",
        f"  Sortino         : {num(metrics.get('sortino'))}",
        f"  Calmar          : {num(metrics.get('calmar'))}",
        "-" * 62,
        f"  交易筆數        : {metrics['trades']}",
        f"  勝率            : {pct(metrics.get('win_rate'))}",
        f"  獲利因子        : {num(metrics.get('profit_factor'))}",
        f"  平均獲利        : {num(metrics.get('avg_win'))}",
        f"  平均虧損        : {num(metrics.get('avg_loss'))}",
        f"  每筆期望值      : {num(metrics.get('expectancy'))}",
        f"  最大連續虧損    : {metrics.get('max_consecutive_losses')} 筆",
        f"  平均持倉        : {num(metrics.get('avg_holding_minutes'))} 分鐘",
        f"  手續費+稅合計   : {num(metrics.get('total_fees'))}",
        f"  最大保證金使用  : {num(metrics.get('max_margin_used'))}",
        "=" * 62,
    ]
    return "\n".join(lines)
