#!/usr/bin/env python3
"""KILL_SWITCH 急停演練（paper 層，不下真單）。

驗證「引擎持倉中 → 建 KILL_SWITCH → _emergency_stop → _flatten_all（平倉放行）→ 部位 flat → 停止」。

broker 層的 reduce_only 檢查（開倉拒、平倉放行）另由單元測試
`test_kill_switch_blocks_open_but_allows_close` 驗證。

用法：
  .venv\\Scripts\\python.exe scripts\\drill_kill_switch.py
"""
from __future__ import annotations

import queue
import sys
import tempfile
from datetime import datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

from tw_futures.broker.paper import PaperBroker  # noqa: E402
from tw_futures.config import Config  # noqa: E402
from tw_futures.engine.live import LiveEngine  # noqa: E402
from tw_futures.models import Position  # noqa: E402
from tw_futures.notify import Notifier  # noqa: E402
from tw_futures.risk.manager import RiskManager  # noqa: E402
from tw_futures.strategy.base import Strategy  # noqa: E402


class _FakeSession:
    def __init__(self):
        self.tick_queue = queue.Queue()
        self.latest = {}
        self.resolved = []
        self.subscribed = []

    def resolve(self, spec):
        self.resolved.append(spec.underlying)
        return spec

    def subscribe(self, spec):
        self.subscribed.append(spec.underlying)


class _NoopStrategy(Strategy):
    name = "noop"

    def __init__(self):
        super().__init__({})

    def on_bar(self, bar, position=None):
        return None


def _make_paper_config() -> Config:
    return Config.from_dict({
        "mode": "paper",
        "symbols": [{"underlying": "2330", "product": "QFF", "name": "drill",
                     "multiplier": 100, "margin_rate": 0.135, "base_price": 1500.0}],
        "data": {"source": "synthetic", "synthetic": {"seed": 7, "base_price": 1500.0,
                 "daily_vol": 0.02, "drift": 0.0, "mean_reversion": 0.00003}},
        "strategy": {"name": "ma_cross", "params": {"fast": 5, "slow": 15, "atr_period": 10, "min_bars": 20}},
        "risk": {"equity": 1_000_000, "risk_per_trade_pct": 0.02, "max_position_contracts": 2,
                 "max_daily_loss_pct": 0.05, "max_margin_usage_pct": 0.5,
                 "session_start": "08:50", "session_end": "13:30"},
        "costs": {"fee_per_contract": 40, "tax_rate": 0.00002, "slippage_ticks": 1},
        "execution": {"bar_interval_min": 5, "order_timeout_sec": 5},
        "shioaji": {"simulation": True, "production": False},
    })


def main() -> int:
    drill_dir = Path(tempfile.mkdtemp(prefix="ks_drill_"))
    kill_path = drill_dir / "KILL_SWITCH"
    cfg = _make_paper_config()
    cfg.data.stream_tick_stale_sec = 10**9
    cfg.data.stream_bar_stale_intervals = 10**9
    cfg.data.stream_halt_after_sec = 10**9
    broker = PaperBroker(cfg.risk.equity, cfg.costs)
    engine = LiveEngine(
        config=cfg, session=_FakeSession(), strategy=_NoopStrategy(),
        risk=RiskManager(cfg.risk), broker=broker, journal=None,
        notifier=Notifier(enabled=False), kill_switch_path=kill_path,
    )
    engine._prepare()
    spec = engine.specs["2330"]

    print("=== KILL_SWITCH 急停演練（paper 層）===")
    # 1) 模擬已有持倉：1 口 2330 多單
    broker.positions["2330"] = Position(symbol="2330", qty=1, avg_price=100.0,
                                        multiplier=spec.multiplier)
    print(f"步驟 1：模擬持倉 → { {s: p.qty for s, p in broker.positions.items() if p.qty} }")

    # 2) 建 KILL_SWITCH
    kill_path.write_text("drill: manual kill", encoding="utf-8")
    print(f"步驟 2：建 KILL_SWITCH 檔案 → {kill_path.name}")

    # 3) 引擎偵測 → 急停（等同 run 迴圈的 _kill_switch_active 分支）
    engine._emergency_stop("演練：偵測到 KILL_SWITCH 檔案")
    pos_after = {s: p.qty for s, p in broker.positions.items() if p.qty}
    print(f"步驟 3：急停後持倉 → {pos_after or '空手（已平倉）'}")
    print(f"        引擎狀態 → {'已停止' if not engine._running else '仍在跑'}")

    # 4) 判定
    ok = (not pos_after) and (not engine._running)
    print("")
    if ok:
        print("✅ 演練通過：KILL_SWITCH → flatten（平倉放行）→ 部位歸零 → 引擎停止")
    else:
        print("❌ 演練失敗：急停後仍持倉或引擎未停")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
