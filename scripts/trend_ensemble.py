#!/usr/bin/env python3
"""Multi-lookback trend ensemble vs TAIEX total-return benchmark."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd


def load_mtx(path: str = "data/finmind/market/MTX_front.csv") -> pd.DataFrame:
    df = pd.read_csv(path, parse_dates=["date"]).sort_values("date")
    for col in ("open", "high", "low", "close"):
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df = df.dropna(subset=["open", "high", "low", "close"]).set_index("date")
    df["ret"] = df["close"].pct_change().fillna(0.0)
    return df


def donchian(df, entry, exit):
    upper = df.high.rolling(entry, min_periods=entry).max().shift(1)
    lower = df.low.rolling(entry, min_periods=entry).min().shift(1)
    ex_low = df.low.rolling(exit, min_periods=exit).min().shift(1)
    ex_high = df.high.rolling(exit, min_periods=exit).max().shift(1)
    pos = 0; out = []
    for c, up, lo, xl, xh in zip(df.close, upper, lower, ex_low, ex_high):
        if pd.isna(up) or pd.isna(lo): out.append(0); continue
        if pos == 0:
            if c > up: pos = 1
            elif c < lo: pos = -1
        elif pos == 1 and c < xl: pos = 0
        elif pos == -1 and c > xh: pos = 0
        out.append(pos)
    return pd.Series(out, index=df.index, dtype=float)


def tsmom(df, lookback):
    return pd.Series(np.sign(df.close / df.close.shift(lookback) - 1), index=df.index).fillna(0.0)


def ma(df, fast, slow):
    f = df.close.rolling(fast).mean(); s = df.close.rolling(slow).mean()
    return pd.Series(np.where(f > s, 1.0, np.where(f < s, -1.0, 0.0)), index=df.index)


def metrics(net: pd.Series) -> dict:
    eq = (1 + net).cumprod(); years = len(net) / 252; dd = eq / eq.cummax() - 1
    return {"days": len(net), "total_return": float(eq.iloc[-1] - 1), "cagr": float(eq.iloc[-1] ** (1 / years) - 1), "sharpe": float(net.mean() / net.std(ddof=1) * np.sqrt(252)), "max_drawdown": float(dd.min())}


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
