#!/usr/bin/env python3
"""Multi-lookback trend ensemble vs TAIEX total-return benchmark."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from tw_futures.research.trend import (
    donchian_positions as _donchian,
    ma_positions as _ma,
    performance as _performance,
    tsmom_positions as _tsmom,
)


def load_mtx(path: str = "data/finmind/market/MTX_front.csv") -> pd.DataFrame:
    df = pd.read_csv(path, parse_dates=["date"]).sort_values("date")
    for col in ("open", "high", "low", "close"):
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df = df.dropna(subset=["open", "high", "low", "close"]).set_index("date")
    df["ret"] = df["close"].pct_change().fillna(0.0)
    return df


def donchian(df, entry, exit):
    return _donchian(df, entry, exit)


def tsmom(df, lookback):
    return _tsmom(df, lookback)


def ma(df, fast, slow):
    return _ma(df, fast, slow)


def metrics(net: pd.Series) -> dict:
    return _performance(net)


def main() -> int:
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--price-file", default="data/finmind/market/MTX_front.csv")
    args = parser.parse_args()
    mtx = load_mtx(args.price_file)
    taiex = pd.read_csv("data/finmind/market/TAIEX.csv", parse_dates=["date"]).set_index("date")["close"].reindex(mtx.index).ffill()
    taiex_ret = taiex.pct_change().fillna(0)
    components = {
        "donchian_55_20": donchian(mtx, 55, 20),
        "tsmom_63": tsmom(mtx, 63),
        "tsmom_126": tsmom(mtx, 126),
        "ma_20_60": ma(mtx, 20, 60),
    }
    ensemble = sum(components.values()) / len(components)
    vol = mtx.ret.rolling(20).std() * np.sqrt(252)
    rows = []; curves = pd.DataFrame(index=mtx.index)
    for target in (0.10, 0.12, 0.15):
        scale = (target / vol).clip(upper=1.0).shift(1).fillna(0.0)
        pos = (ensemble * scale).clip(-1, 1)
        turnover = pos.diff().abs().fillna(pos.abs())
        net = pos * mtx.ret - turnover * 2 / 10000
        curves[f"ensemble_{int(target*100)}"] = (1 + net).cumprod()
        rows.append({"version": f"ensemble_{int(target*100)}", "target_vol": target, **metrics(net), "avg_exposure": float(pos.abs().mean())})
    # individual best components no vol target
    for name, sig in components.items():
        pos = sig.shift(1).fillna(0); turnover = pos.diff().abs().fillna(pos.abs())
        net = pos * mtx.ret - turnover * 2 / 10000
        curves[name] = (1 + net).cumprod()
        rows.append({"version": name, "target_vol": np.nan, **metrics(net), "avg_exposure": float(pos.abs().mean())})
    for name, ret in [("TAIEX_TR", taiex_ret), ("MTX_BH", mtx.ret)]:
        curves[name] = (1 + ret).cumprod(); rows.append({"version": name, "target_vol": np.nan, **metrics(ret), "avg_exposure": 1.0})
    out = Path("reports/trend_ensemble"); out.mkdir(parents=True, exist_ok=True)
    frame = pd.DataFrame(rows).sort_values("sharpe", ascending=False)
    frame.to_csv(out / "metrics.csv", index=False, encoding="utf-8")
    curves.to_csv(out / "equity.csv", encoding="utf-8")
    # yearly
    yearly = []
    for col in curves.columns:
        r = curves[col].pct_change().fillna(0)
        for y, g in r.groupby(r.index.year):
            yearly.append({"version": col, "year": y, "return": float((1 + g).prod() - 1)})
    pd.DataFrame(yearly).pivot(index="year", columns="version", values="return").to_csv(out / "yearly.csv", encoding="utf-8")
    print(frame.to_string(index=False))
    print("\nYearly")
    print(pd.read_csv(out / "yearly.csv").to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
