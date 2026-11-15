#!/usr/bin/env python3
"""多市場 trend ensemble 組合：TX + TF + XIF + GTF。"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from trend_ensemble import donchian, load_mtx, ma, metrics, tsmom

MARKETS = ["TX", "TF", "XIF", "GTF"]


def market_position(code: str, target_vol: float = 0.15) -> tuple[pd.Series, pd.Series]:
    df = load_mtx(f"data/taifex/index/{code}_rolladj.csv")
    comp = {
        "dc": donchian(df, 55, 20),
        "t63": tsmom(df, 63),
        "t126": tsmom(df, 126),
        "ma": ma(df, 20, 60),
    }
    signal = sum(comp.values()) / len(comp)
    vol = df.ret.rolling(20).std() * np.sqrt(252)
    scale = (target_vol / vol).clip(upper=1.0).shift(1).fillna(0.0)
    pos = (signal * scale).clip(-1, 1)
    return pos, df.ret


def main() -> int:
    positions = {}
    returns = {}
    for code in MARKETS:
        pos, ret = market_position(code)
        positions[code] = pos
        returns[code] = ret
    pos = pd.DataFrame(positions)
    ret = pd.DataFrame(returns)
    # equal weight across available markets, then scale portfolio to target vol
    rows = []
    out = Path("reports/multi_market_portfolio"); out.mkdir(parents=True, exist_ok=True)
    curves = pd.DataFrame(index=pos.index)
    for target in (0.10, 0.12, 0.15):
        gross = sum(pos[code].fillna(0) for code in MARKETS) / len(MARKETS)
        raw = sum(pos[code].fillna(0) * ret[code].fillna(0) for code in MARKETS) / len(MARKETS)
        vol = raw.rolling(20).std() * np.sqrt(252)
        scale = (target / vol).clip(upper=1.0).shift(1).fillna(0.0)
        gross = (gross * scale).clip(-1, 1)
        # rebuild returns using scaled net position per market
        net = gross * (raw / gross.replace(0, np.nan)).fillna(0)  # not ideal; use portfolio vol scale on raw
        # cost approximation: scale trades by average market weight
        turnover = gross.diff().abs().fillna(gross.abs())
        net = (raw * scale) - turnover * 2 / 10000
        curves[f"portfolio_{target}"] = (1 + net).cumprod()
        rows.append({"version": f"portfolio_{int(target*100)}", **metrics(net), "avg_gross": float(gross.abs().mean())})
    taiex = pd.read_csv("data/finmind/market/TAIEX.csv", parse_dates=["date"]).set_index("date")["close"].reindex(pos.index).ffill()
    tr = taiex.pct_change().fillna(0)
    curves["TAIEX_TR"] = (1 + tr).cumprod()
    rows.append({"version": "TAIEX_TR", **metrics(tr), "avg_gross": 1.0})
    frame = pd.DataFrame(rows).sort_values("sharpe", ascending=False)
    frame.to_csv(out / "metrics.csv", index=False, encoding="utf-8")
    curves.to_csv(out / "equity.csv", encoding="utf-8")
    print(frame.to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
