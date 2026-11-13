#!/usr/bin/env python3
"""Shioaji 模擬環境 smoke test。

安全原則：
- 預設 dry-run：不登入、不送單，只印出將執行的檢查。
- `--run` 才登入，且只允許 simulation。
- `--place-order` 才送 1 口 IOC；預設為非可成交限價（測試委託/取消，不成交）。
- `--marketable` 才送可成交限價（仍為 simulation）。
- production / simulation=false 一律拒絕送單。

用法：
    python scripts/shioaji_smoke.py                 # dry-run
    python scripts/shioaji_smoke.py --run           # login + 唯讀 checks
    python scripts/shioaji_smoke.py --run --place-order
    python scripts/shioaji_smoke.py --run --place-order --marketable

注意：需要本機 .env 的 SJ_API_KEY / SJ_SEC_KEY；不要把金鑰貼到對話。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional

from tw_futures.broker.shioaji import ShioajiBroker, ShioajiSession
from tw_futures.config import Config
from tw_futures.constants import TAIPEI
from tw_futures.contracts import ContractSpec
from tw_futures.data.shioaji_feed import kbars_to_frame


@dataclass
class CheckResult:
    name: str
    status: str  # PASS / FAIL / SKIP
    detail: str = ""


@dataclass
class SmokeReport:
    results: List[CheckResult] = field(default_factory=list)

    def add(self, name: str, status: str, detail: str = "") -> None:
        self.results.append(CheckResult(name, status, detail))

    @property
    def failed(self) -> bool:
        return any(r.status == "FAIL" for r in self.results)

    def print(self, as_json: bool = False) -> None:
        if as_json:
            print(json.dumps([
                {"name": r.name, "status": r.status, "detail": r.detail}
                for r in self.results
            ], ensure_ascii=False, indent=2))
            return
        for result in self.results:
            icon = {"PASS": "✅", "FAIL": "❌", "SKIP": "⏭️"}.get(result.status, "?")
            print(f"{icon} {result.name}: {result.status}")
            if result.detail:
                print(f"   {result.detail}")


def _load_dotenv() -> None:
    try:
        from pathlib import Path

        from dotenv import load_dotenv
    except ImportError:
        return
    # 明確指定路徑；stdin / 不同 cwd 下 find_dotenv() 會失敗
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")


def _mask(value: str) -> str:
    if not value:
        return "(empty)"
    return value[:4] + "..." + value[-2:] if len(value) > 8 else "***"


def _in_session(now: Optional[datetime] = None) -> bool:
    now = now or datetime.now(tz=TAIPEI)
    return now.weekday() < 5 and (9 * 60 <= now.hour * 60 + now.minute <= 13 * 60 + 30)


def _resolve_symbol(session: ShioajiSession, symbol: str) -> ContractSpec:
    base = ContractSpec.from_symbol_config(
        next(s for s in session.config.symbols if s.underlying == symbol)
    )
    return session.resolve(base)


def _step_version(report: SmokeReport) -> Optional[str]:
    try:
        import shioaji as sj

        version = getattr(sj, "__version__", "unknown")
        report.add("S1 import/version", "PASS", f"shioaji {version}")
        return version
    except Exception as exc:
        report.add("S1 import/version", "FAIL", f"{type(exc).__name__}: {exc}")
        return None


def _step_login(report: SmokeReport, cfg: Config) -> Optional[ShioajiSession]:
    if cfg.shioaji.production or not cfg.shioaji.simulation:
        report.add("S2 simulation login", "FAIL", "拒絕：production / simulation=false")
        return None
    if not cfg.shioaji.api_key or not cfg.shioaji.secret_key:
        report.add("S2 simulation login", "FAIL", "缺少 SJ_API_KEY / SJ_SEC_KEY（請在本機 .env 設定）")
        return None
    try:
        session = ShioajiSession(cfg).connect()
    except Exception as exc:
        report.add("S2 simulation login", "FAIL", f"{type(exc).__name__}: {exc}")
        return None
    accounts = len(session.accounts)
    has_futopt = getattr(session.api, "futopt_account", None) is not None
    report.add(
        "S2 simulation login",
        "PASS" if has_futopt else "FAIL",
        f"accounts={accounts}, futopt_account={'yes' if has_futopt else 'no'}",
    )
    return session if has_futopt else None


def _step_contract(report: SmokeReport, session: ShioajiSession, symbol: str) -> Optional[ContractSpec]:
    try:
        spec = _resolve_symbol(session, symbol)
        report.add(
            "S3 contract resolve",
            "PASS",
            f"{spec.underlying} -> {spec.product} multiplier={spec.multiplier:g} tick={spec.tick:g}",
        )
        return spec
    except Exception as exc:
        report.add("S3 contract resolve", "FAIL", f"{type(exc).__name__}: {exc}")
        return None


def _step_snapshot(report: SmokeReport, session: ShioajiSession, spec: ContractSpec) -> None:
    if not _in_session():
        report.add("S4 snapshot", "SKIP", "非交易時段")
        return
    try:
        snap = session.snapshot(spec)
        ok = snap.get("close", 0) > 0
        report.add(
            "S4 snapshot",
            "PASS" if ok else "SKIP",
            f"close={snap.get('close')} bid={snap.get('bid')} ask={snap.get('ask')}",
        )
    except Exception as exc:
        report.add("S4 snapshot", "FAIL", f"{type(exc).__name__}: {exc}")


def _step_stream(
    report: SmokeReport, session: ShioajiSession, spec: ContractSpec, wait_sec: float
) -> None:
    if not _in_session():
        report.add("S5 tick/bidask", "SKIP", "非交易時段")
        return
    try:
        session.subscribe(spec)
        deadline = time.monotonic() + max(1.0, wait_sec)
        while time.monotonic() < deadline:
            tick = session.latest.get(spec.underlying)
            book = session.book_for(spec.underlying)
            if tick is not None and book is not None:
                report.add(
                    "S5 tick/bidask",
                    "PASS",
                    f"price={tick.price} bid={book.best_bid} ask={book.best_ask} "
                    f"levels={len(book.bids)}/{len(book.asks)}",
                )
                return
            time.sleep(0.25)
        report.add("S5 tick/bidask", "SKIP", f"{wait_sec:.0f}s 內未收到 tick+book")
    except Exception as exc:
        report.add("S5 tick/bidask", "FAIL", f"{type(exc).__name__}: {exc}")


def _step_kbars(report: SmokeReport, session: ShioajiSession, spec: ContractSpec) -> None:
    end = date.today()
    start = end - timedelta(days=10)
    try:
        contract = session.contract_for(spec)
        kbars = session.api.kbars(
            contract=contract, start=start.isoformat(), end=end.isoformat()
        )
        frame = kbars_to_frame(kbars)
        if frame.empty:
            report.add("S6 kbars", "SKIP", f"{start}~{end} 無資料")
            return
        report.add(
            "S6 kbars",
            "PASS",
            f"rows={len(frame)} first={frame.index[0].isoformat()} last={frame.index[-1].isoformat()}",
        )
    except Exception as exc:
        report.add("S6 kbars", "FAIL", f"{type(exc).__name__}: {exc}")


def _step_account(
    report: SmokeReport, session: ShioajiSession, cfg: Config, spec: ContractSpec
) -> None:
    try:
        broker = ShioajiBroker(session, cfg)
        broker.sync_positions([spec])
        snapshot = broker.account_snapshot(force=True)
        report.add(
            "S9 margin/positions",
            "PASS" if snapshot.source == "shioaji" else "SKIP",
            f"equity={snapshot.equity:,.0f} available={snapshot.available_margin} "
            f"source={snapshot.source} positions={len(snapshot.positions)}",
        )
    except Exception as exc:
        report.add("S9 margin/positions", "FAIL", f"{type(exc).__name__}: {exc}")


def _step_order(
    report: SmokeReport,
    session: ShioajiSession,
    spec: ContractSpec,
    marketable: bool,
) -> None:
    if not _in_session():
        report.add("S7/S8 place/cancel", "SKIP", "非交易時段；不送單")
        return
    try:
        import shioaji as sj

        snap = session.snapshot(spec)
        bid = snap.get("bid") or snap.get("close")
        ask = snap.get("ask") or snap.get("close")
        if not bid or not ask:
            report.add("S7/S8 place/cancel", "SKIP", "沒有有效 bid/ask")
            return

        if marketable:
            price = spec.marketable_price(ask, True)
            side = sj.Action.Buy
        else:
            # 買價低於市價，IOC 不成交；用來測試委託/取消，不產生部位
            price = max(spec.tick, bid - spec.tick * 5)
            side = sj.Action.Buy

        order = sj.FuturesOrder(
            price=float(price),
            quantity=1,
            action=side,
            price_type=sj.FuturesPriceType.LMT,
            time_in_force=sj.TimeInForce.IOC,
            octype=sj.FuturesOCType.Auto,
            account=session.api.futopt_account,
        )
        contract = session.contract_for(spec)
        trade = session.api.place_order(contract, order)
        order_id = getattr(getattr(trade, "order", None), "id", None)
        deadline = time.monotonic() + 5.0
        status = str(getattr(getattr(trade, "status", None), "status", "Unknown"))
        while time.monotonic() < deadline:
            session.api.update_status(trade=trade)
            status = str(getattr(getattr(trade, "status", None), "status", status))
            if status in ("Filled", "PartFilled", "Cancelled", "Failed", "Rejected"):
                break
            time.sleep(0.2)
        deal_qty = getattr(getattr(trade, "status", None), "deal_quantity", 0)
        report.add(
            "S7 place order",
            "PASS" if status not in ("Failed", "Rejected") else "FAIL",
            f"id={order_id} status={status} deal_quantity={deal_qty} price={price}",
        )
        if not marketable and status not in ("Filled", "PartFilled", "Cancelled"):
            try:
                session.api.cancel_order(trade)
                report.add("S8 cancel order", "PASS", f"id={order_id} requested")
            except Exception as exc:
                report.add("S8 cancel order", "FAIL", f"{type(exc).__name__}: {exc}")
        else:
            report.add("S8 cancel order", "SKIP", f"status={status} 不需要取消")
    except Exception as exc:
        report.add("S7/S8 place/cancel", "FAIL", f"{type(exc).__name__}: {exc}")


def run(args: argparse.Namespace) -> SmokeReport:
    report = SmokeReport()
    cfg = Config.load(args.config)
    _load_dotenv()  # 必须在 Config 讀 env 前？Config 的 property 是動態讀取，這裡仍有效

    if not args.run:
        report.add("dry-run", "SKIP", "未登入；加上 --run 才會執行唯讀 checks")
        report.add("S2 login", "SKIP", "需要 --run")
        report.add("S7/S8 order", "SKIP", "需要 --run --place-order")
        return report

    _step_version(report)
    session = _step_login(report, cfg)
    if session is None:
        return report
    try:
        spec = _step_contract(report, session, args.symbol)
        if spec is None:
            return report
        _step_snapshot(report, session, spec)
        _step_stream(report, session, spec, args.wait_sec)
        _step_kbars(report, session, spec)
        _step_account(report, session, cfg, spec)
        if args.place_order:
            _step_order(report, session, spec, args.marketable)
        else:
            report.add("S7/S8 order", "SKIP", "未加 --place-order")
        report.add("S10 session close", "PASS", "準備關閉")
    finally:
        try:
            session.close()
        except Exception as exc:
            report.add("S10 session close", "FAIL", f"{type(exc).__name__}: {exc}")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Shioaji simulation smoke test")
    parser.add_argument("--config", default="config/config.yaml")
    parser.add_argument("--symbol", default="2330")
    parser.add_argument("--run", action="store_true", help="實際登入模擬環境（預設 dry-run）")
    parser.add_argument("--place-order", action="store_true", help="送 1 口 IOC（需 --run）")
    parser.add_argument(
        "--marketable", action="store_true", help="可成交限價；預設為不可成交限價"
    )
    parser.add_argument("--wait-sec", type=float, default=15.0)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    if args.place_order and not args.run:
        parser.error("--place-order 必須搭配 --run")
    if args.marketable and not args.place_order:
        parser.error("--marketable 必須搭配 --place-order")
    if args.place_order and os.environ.get("ENABLE_LIVE_TRADING", "").lower() == "true":
        parser.error("偵測到 ENABLE_LIVE_TRADING=true；smoke test 只允許 simulation")

    report = run(args)
    report.print(as_json=args.json)
    return 1 if report.failed else 0


if __name__ == "__main__":
    sys.exit(main())
