#!/usr/bin/env python3
"""同一 trend ensemble 在 MTX / TE / TF / TX 等市場的第二市場驗證。"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from trend_ensemble import donchian, load_mtx, ma, metrics, tsmom


def analyze(path: Path, target_vol: float = 0.15) -> dict:
    mtx = load_mtx(str(path))
    components = {
        "donchian_55_20": donchian(mtx, 55, 20),
        "tsmom_63": tsmom(mtx, 63),
        "tsmom_126": tsmom(mtx, 126),
        "ma_20_60": ma(mtx, 20, 60),
    }
    ensemble = sum(components.values()) / len(components)
    vol = mtx.ret.rolling(20).std() * (252 ** 0.5)
    scale = (target_vol / vol).clip(upper=1.0).shift(1).fillna(0.0)
    pos = (ensemble * scale).clip(-1, 1)
    turnover = pos.diff().abs().fillna(pos.abs())
    net = pos * mtx.ret - turnover * 2 / 10000
    is_net = net.loc[: "2021-12-31"]
    oos_net = net.loc["2022-01-01":]
    return {
        "market": path.stem,
        **{f"full_{k}": v for k, v in metrics(net).items()},
        **{f"is_{k}": v for k, v in metrics(is_net).items()},
        **{f"oos_{k}": v for k, v in metrics(oos_net).items()},
        "avg_exposure": float(pos.abs().mean()),
        "bh_cagr": float((1 + mtx.ret).cumprod().iloc[-1] ** (252 / len(mtx)) - 1),
    }


def main() -> int:
    rows = []
    for code in ("MTX", "TE", "TF", "TX", "XIF", "GTF", "T5F"):
        path = Path(f"data/taifex/index/{code}_rolladj.csv")
        if not path.exists():
            continue
        rows.append(analyze(path))
    frame = pd.DataFrame(rows).sort_values("full_sharpe", ascending=False)
    out = Path("reports/multi_market"); out.mkdir(parents=True, exist_ok=True)
    frame.to_csv(out / "metrics.csv", index=False, encoding="utf-8")
    print(frame.to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
