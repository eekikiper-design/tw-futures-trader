"""期現基差套利「盯盤狀態機」：掃描→訊號→資金→進場→持至結算→出場→下一筆。

注意：basis 訊號目前來自日線（有 15 分鐘錯位 phantom），本模組是「營運流程框架」，
     真實獲利需等 tick/1分K 後回填 basis 訊號。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Dict, List, Optional

import pandas as pd


@dataclass(frozen=True)
class CashCarryConfig:
    capital: float
    threshold: float            # 正價差目標區間下限（basis %）
    window_days: int = 40       # 近 N 日結算才掃描
    multiplier: int = 2000
    buffer: float = 0.30
    margin_rate: float = 0.135


@dataclass
class Position:
    symbol: str
    entry_date: date
    expiry: date
    entry_basis_pct: float
    entry_futures: float
    entry_spot: float
    capital: float


@dataclass
class Trade:
    symbol: str
    entry_date: date
    exit_date: date
    entry_basis_pct: float
    capital: float
    pnl: float                  # phantom（日線 basis 收斂，非真實）


class CashCarryEngine:
    def __init__(self, config: CashCarryConfig, margin_map: Dict[str, float] | None = None):
        self.config = config
        self.margin_map = margin_map or {}
        self.cash = config.capital
        self.open: Dict[str, Position] = {}
        self.trades: List[Trade] = []

    def position_capital(self, symbol: str, spot: float) -> float:
        mr = self.margin_map.get(symbol, self.config.margin_rate)
        return self.config.multiplier * spot * (1 + mr + self.config.buffer)

    def candidates(self, today: date, frame: pd.DataFrame) -> pd.DataFrame:
        """frame 需含 date, symbol, expiry, front_close, spot, basis_pct。"""
        if frame.empty:
            return pd.DataFrame()
        m = frame[pd.to_datetime(frame["date"]).dt.date == today].copy()
        if m.empty:
            return m
        m["days_to_expiry"] = (pd.to_datetime(m["expiry"]) - pd.to_datetime(today)).dt.days
        m = m[(m["days_to_expiry"] >= 1) & (m["days_to_expiry"] <= self.config.window_days)]
        m = m[m["basis_pct"] >= self.config.threshold]
        return m.sort_values("basis_pct", ascending=False)

    def enter(self, today: date, row: pd.Series) -> Optional[Position]:
        sym = str(row["symbol"])
        if sym in self.open:
            return None
        cap = self.position_capital(sym, float(row["spot"]))
        if cap > self.cash:
            return None
        self.cash -= cap
        p = Position(symbol=sym, entry_date=today, expiry=pd.Timestamp(row["expiry"]).date(),
                     entry_basis_pct=float(row["basis_pct"]), entry_futures=float(row["front_close"]),
                     entry_spot=float(row["spot"]), capital=cap)
        self.open[sym] = p
        return p

    def settle(self, today: date, exit_basis_pct: float = 0.0) -> List[Trade]:
        """到期結算出場，回補資金。exit_basis_pct 預設 0（到期收斂）。"""
        exits = []
        for sym in list(self.open):
            p = self.open[sym]
            if p.expiry == today:
                pnl = (p.entry_basis_pct - exit_basis_pct) * p.capital  # phantom
                self.cash += p.capital
                self.trades.append(Trade(sym, p.entry_date, today, p.entry_basis_pct, p.capital, pnl))
                exits.append(self.trades[-1])
                del self.open[sym]
        return exits

    def step(self, today: date, frame: pd.DataFrame) -> dict:
        """一日流程：先結算出場，再掃描進場。"""
        exits = self.settle(today)
        entered = []
        for _, row in self.candidates(today, frame).iterrows():
            p = self.enter(today, row)
            if p:
                entered.append(p)
        return {"date": today, "exits": exits, "entered": entered, "open_positions": len(self.open), "cash": self.cash}
