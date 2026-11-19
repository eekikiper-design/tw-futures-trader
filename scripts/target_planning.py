#!/usr/bin/env python3
"""目標設定表：部署比例 × 每筆月報酬 → 年化複利，反推所需條件。"""

from __future__ import annotations

import argparse


def annualized(deployment: float, per_trade: float) -> float:
    return (1 + deployment * per_trade) ** 12 - 1


def required_per_trade(deployment: float, target: float) -> float:
    # (1 + d*r)^12 - 1 = target  →  d*r = (1+target)^(1/12) - 1
    return ((1 + target) ** (1 / 12) - 1) / deployment


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--capital", type=float, default=3_600_000)
    ap.add_argument("--target", type=float, default=0.18)
    ap.add_argument("--deployment-cap", type=float, default=0.86, help="容量模型能達到的部署上限（標準 0.86 / 小型 0.15）")
    args = ap.parse_args()

    print(f"資金 {args.capital:,.0f}，目標年化 {args.target:.1%}\n")
    dep = [0.2, 0.4, 0.6, 0.8, 1.0]
    ret = [0.005, 0.01, 0.015, 0.02, 0.025, 0.03]
    print("年化複利矩陣 (部署比例 × 每筆月報酬):")
    print(f"{'每筆月報酬':>10}" + "".join(f"{d:>9.0%}" for d in dep))
    for r in ret:
        print(f"{r:>10.1%}" + "".join(f"{annualized(d, r):>9.1%}" for d in dep))

    print("\n要達目標，各部署比例所需每筆月報酬:")
    for d in dep:
        need = required_per_trade(d, args.target)
        print(f"  部署 {d:.0%} → 每筆月報酬需 {need:.2%}")

    cap = args.deployment_cap
    need_at_cap = required_per_trade(cap, args.target)
    real = annualized(cap, 0.01)  # 現實每筆 1.0%
    print(f"\n以部署上限 {cap:.0%}（容量模型）:")
    print(f"  要達 {args.target:.1%} → 每筆月報酬需 {need_at_cap:.2%}")
    print(f"  現實每筆 1.0% → 年化僅 {real:.1%}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
