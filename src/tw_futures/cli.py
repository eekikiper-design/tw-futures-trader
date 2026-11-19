"""命令列介面。

用法：
    python -m tw_futures strategies
    python -m tw_futures backtest --config config/config.yaml
    python -m tw_futures backtest --start 2026-01-01 --end 2026-06-30 --source synthetic
    python -m tw_futures download --start 2025-01-01 --end 2026-06-30
    python -m tw_futures paper --duration 3600
    python -m tw_futures live --confirm-live
    python -m tw_futures doctor
    python -m tw_futures contracts
    python -m tw_futures lookahead-gate --file scripts/my_strategy.py
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import List, Optional

from .config import Config, ConfigError
from .logger import setup_logging
from .storage import TradeJournal


# ---------------------------------------------------------------------------
# 共用工具
# ---------------------------------------------------------------------------
def _load_dotenv() -> None:
    try:
        from dotenv import load_dotenv

        load_dotenv()
    except ImportError:  # pragma: no cover
        pass


def _parse_date(text: Optional[str], default: date) -> date:
    if not text:
        return default
    try:
        return date.fromisoformat(text)
    except ValueError as exc:
        raise SystemExit(f"日期格式錯誤：{text}（應為 YYYY-MM-DD）") from exc


def _config(args) -> Config:
    try:
        return Config.load(args.config)
    except ConfigError as exc:
        raise SystemExit(f"設定錯誤：{exc}") from exc


def _journal(args, enabled: bool = True) -> Optional[TradeJournal]:
    if not enabled or getattr(args, "no_journal", False):
        return None
    return TradeJournal(getattr(args, "journal", "data/journal.sqlite"))


def _prepare_runtime(args) -> Config:
    _load_dotenv()
    config = _config(args)
    setup_logging(config.logging.level, config.logging.dir)
    return config


# ---------------------------------------------------------------------------
# backtest
# ---------------------------------------------------------------------------
def cmd_backtest(args) -> int:
    from .broker.paper import PaperBroker
    from .data.base import make_feed
    from .engine.backtest import BacktestEngine, save_backtest_outputs
    from .risk.manager import RiskManager
    from .strategy import STRATEGIES, create_strategy

    config = _prepare_runtime(args)
    if args.source:
        config.data.source = args.source
    if getattr(args, "strategy", None):
        config.strategy.name = args.strategy
        config.strategy.params = STRATEGIES[args.strategy].default_params()
    if getattr(args, "interval", None):
        config.execution.bar_interval_min = int(args.interval)
    if getattr(args, "symbols", None):
        wanted = {item.strip() for item in args.symbols.split(",") if item.strip()}
        config.symbols = [s for s in config.symbols if s.underlying in wanted]
        if not config.symbols:
            raise SystemExit(f"--symbols 沒有符合的標的：{args.symbols}")
    if getattr(args, "risk_pct", None) is not None:
        config.risk.risk_per_trade_pct = float(args.risk_pct)
    end = _parse_date(args.end, date.today())
    start = _parse_date(args.start, end - timedelta(days=max(args.days, 1)))
    if start > end:
        raise SystemExit("--start 不可晚於 --end")

    gate_enabled = config.data.quality_gate if getattr(args, "quality_gate", None) is None else bool(args.quality_gate)
    if gate_enabled and config.data.source == "csv":
        from .quality_gate import enforce_csv_quality

        reports = enforce_csv_quality(
            config, start=start, end=end,
            min_score=getattr(args, "quality_min_score", None),
        )
        print("資料品質 gate：")
        for report in reports:
            print(f"  {report.symbol}: {report.score:.1f}/100" + ("（通過）" if report.score >= config.data.quality_min_score else ""))

    session = None
    try:
        feed = make_feed(config)
        if config.data.source == "shioaji":
            from .broker.shioaji import ShioajiSession

            session = ShioajiSession(config).connect()
            feed = make_feed(config, api=session)

        strategy = create_strategy(config.strategy.name, config.strategy.params)
        if args.stop_mode != "strategy" or args.rr is not None:
            from .strategy.stop_overlay import StopOverlayStrategy

            strategy = StopOverlayStrategy(
                strategy,
                stop_mode=args.stop_mode,
                stop_atr=args.stop_atr,
                swing_bars=args.stop_swing_bars,
                buffer_atr=args.stop_buffer_atr,
                rr=args.rr,
            )
        risk = RiskManager(config.risk)
        broker = PaperBroker(config.risk.equity, config.costs)
        journal = _journal(args)
        engine = BacktestEngine(config, feed, strategy, risk, broker, journal)
        if journal is not None:
            journal.start_run("backtest", config.to_summary_dict())

        print(f"開始回測：{start} ~ {end}｜{config.summary()}")
        result = engine.run(start, end)
        print(result.summary_text())

        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_dir = Path(args.output) if args.output else config.reports.dir / f"backtest_{stamp}"
        paths = save_backtest_outputs(result, output_dir)
        print("輸出檔案：")
        for name, path in paths.items():
            print(f"  - {name}: {path}")
        return 0
    finally:
        if journal is not None:
            journal.close()
        if session is not None:
            session.close()


# ---------------------------------------------------------------------------
# paper / live
# ---------------------------------------------------------------------------
def _build_live_components(config: Config, args, paper: bool):
    from .broker.paper import PaperBroker
    from .broker.shioaji import ShioajiBroker, ShioajiSession
    from .notify import Notifier
    from .risk.manager import RiskManager
    from .strategy import create_strategy

    if config.data.source != "shioaji":
        print("paper/live 模式需要 Shioaji 行情，已自動將 data.source 切換為 shioaji")
        config.data.source = "shioaji"

    session = ShioajiSession(config).connect()
    strategy = create_strategy(config.strategy.name, config.strategy.params)
    if args.stop_mode != "strategy" or args.rr is not None:
        from .strategy.stop_overlay import StopOverlayStrategy

        strategy = StopOverlayStrategy(
            strategy,
            stop_mode=args.stop_mode,
            stop_atr=args.stop_atr,
            swing_bars=args.stop_swing_bars,
            buffer_atr=args.stop_buffer_atr,
            rr=args.rr,
        )
    risk = RiskManager(config.risk)
    broker = PaperBroker(config.risk.equity, config.costs) if paper else ShioajiBroker(session, config)
    journal = _journal(args)
    notifier = Notifier(enabled=not getattr(args, "no_notify", False))
    return session, strategy, risk, broker, journal, notifier


def _with_runner_lock(args, mode: str):
    from contextlib import nullcontext
    from .runner import RunnerLock

    if getattr(args, "no_lock", False):
        return nullcontext()
    return RunnerLock(getattr(args, "lock_file", "data/runner.lock"), mode=mode)


def _build_with_retry(args, config, paper: bool):
    from .runner import retry_call

    attempts = max(1, int(getattr(args, "retry", 1) or 1))
    return retry_call(
        lambda: _build_live_components(config, args, paper=paper),
        attempts=attempts,
        label="建立交易元件",
    )


def cmd_paper(args) -> int:
    from .engine.live import LiveEngine

    config = _prepare_runtime(args)
    config.mode = "paper"
    gate_enabled = config.data.quality_gate if getattr(args, "quality_gate", None) is None else bool(args.quality_gate)
    if gate_enabled:
        from .quality_gate import preflight_cached_quality

        reports = preflight_cached_quality(config, min_score=getattr(args, "quality_min_score", None))
        for report in reports:
            print(f"資料品質 preflight：{report.symbol} {report.score:.1f}/100")
    session = None
    with _with_runner_lock(args, "paper"):
        try:
            session, strategy, risk, broker, journal, notifier = _build_with_retry(
                args, config, paper=True
            )
            engine = LiveEngine(
                config, session, strategy, risk, broker, journal, notifier,
                status_path=args.status,
            )
            print(f"模擬交易開始（不下真單）：{config.summary()}")
            engine.run(args.duration)
            return 0
        finally:
            if session is not None:
                session.close()


def cmd_live(args) -> int:
    from .engine.live import LiveEngine

    config = _prepare_runtime(args)
    config.mode = "live"
    gate_enabled = config.data.quality_gate if getattr(args, "quality_gate", None) is None else bool(args.quality_gate)
    if gate_enabled:
        from .quality_gate import preflight_cached_quality

        reports = preflight_cached_quality(config, min_score=getattr(args, "quality_min_score", None))
        for report in reports:
            print(f"資料品質 preflight：{report.symbol} {report.score:.1f}/100")

    # 多道安全開關：正式環境必須「設定檔 + 環境變數 + CLI 旗標」三者同時成立
    if config.shioaji.production:
        if config.shioaji.simulation:
            raise SystemExit("shioaji.production 與 shioaji.simulation 不可同時為 true")
        if not args.confirm_live:
            raise SystemExit(
                "拒絕啟動：正式環境下單需要加上 --confirm-live，"
                "並設定環境變數 ENABLE_LIVE_TRADING=true"
            )
        if os.environ.get("ENABLE_LIVE_TRADING", "").lower() != "true":
            raise SystemExit(
                "拒絕啟動：請設定環境變數 ENABLE_LIVE_TRADING=true 以確認你了解實盤風險"
            )
        print("=" * 70)
        print("⚠️  正式環境實盤交易：會使用真實資金下單")
        print("    標的：" + ", ".join(f"{s.underlying}({s.product or 'auto'})" for s in config.symbols))
        print("    單日虧損上限：{:.1%}".format(config.risk.max_daily_loss_pct))
        print("    按 Ctrl+C 可中止；如需急停，請在專案根目錄建立 KILL_SWITCH 檔案")
        print("=" * 70)
    else:
        print("目前為 Shioaji 模擬環境（不會動用真錢）；若要正式下單請調整設定。")

    session = None
    with _with_runner_lock(args, "live"):
        try:
            session, strategy, risk, broker, journal, notifier = _build_with_retry(
                args, config, paper=False
            )
            engine = LiveEngine(
                config, session, strategy, risk, broker, journal, notifier,
                status_path=args.status,
            )
            engine.run(args.duration)
            return 0
        finally:
            if session is not None:
                session.close()


# ---------------------------------------------------------------------------
# walkforward（樣本內找參數 → 樣本外驗證）
# ---------------------------------------------------------------------------
def _parse_grid_item(text: str):
    if "=" not in text:
        raise SystemExit(f"--grid 格式錯誤：{text!r}（應為 fast=5,10,20）")
    key, raw_values = text.split("=", 1)
    values = []
    for item in raw_values.split(","):
        item = item.strip()
        if not item:
            continue
        try:
            values.append(int(item))
            continue
        except ValueError:
            pass
        try:
            values.append(float(item))
            continue
        except ValueError:
            values.append(item)
    if not values:
        raise SystemExit(f"--grid {text!r} 沒有提供任何數值")
    return key.strip(), values


def cmd_walkforward(args) -> int:
    from .data.base import make_feed
    from .strategy import STRATEGIES
    from .walkforward import (
        WalkForward,
        log_walkforward_result,
        save_walkforward_outputs,
    )

    config = _prepare_runtime(args)
    if args.source:
        config.data.source = args.source
    end = _parse_date(args.end, date.today())
    start = _parse_date(args.start, end - timedelta(days=max(args.days, 1)))
    if start > end:
        raise SystemExit("--start 不可晚於 --end")

    wf = config.walkforward
    grid = {key: list(values) for key, values in wf.grid.items()}
    for item in args.grid or []:
        key, values = _parse_grid_item(item)
        grid[key] = values

    known = set(STRATEGIES[config.strategy.name].default_params())
    unknown = sorted(set(grid) - known)
    if unknown:
        raise SystemExit(
            f"未知的策略參數：{unknown}；{config.strategy.name} 可用參數：{sorted(known)}"
        )

    session = None
    journal = _journal(args)
    try:
        if journal is not None:
            journal.start_run("walkforward", config.to_summary_dict())
        feed = make_feed(config)
        if config.data.source == "shioaji":
            from .broker.shioaji import ShioajiSession

            session = ShioajiSession(config).connect()
            feed = make_feed(config, api=session)

        runner = WalkForward(
            config,
            feed,
            objective=args.objective or wf.objective,
            min_trades=args.min_trades if args.min_trades is not None else wf.min_trades,
            warmup_days=args.warmup_days if args.warmup_days is not None else wf.warmup_days,
            anchored=args.anchored or wf.anchored,
        )
        try:
            result = runner.run(
                start,
                end,
                is_days=args.is_days or wf.is_days,
                oos_days=args.oos_days or wf.oos_days,
                step_days=args.step_days or wf.step_days,
                grid=grid,
                base_params=config.strategy.params,
            )
        except ValueError as exc:
            raise SystemExit(f"Walk-forward 參數錯誤：{exc}") from exc
        print(result.summary_text())

        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_dir = (
            Path(args.output) if args.output else config.reports.dir / f"walkforward_{stamp}"
        )
        paths = save_walkforward_outputs(result, output_dir)
        if journal is not None:
            log_walkforward_result(journal, result)
        print("輸出檔案：")
        for name, path in paths.items():
            print(f"  - {name}: {path}")
        return 0
    finally:
        if journal is not None:
            journal.close()
        if session is not None:
            session.close()


# ---------------------------------------------------------------------------
# compare（多策略 Walk-forward 比較）
# ---------------------------------------------------------------------------
def cmd_compare(args) -> int:
    from .data.base import make_feed
    from .multi_walkforward import (
        MultiWalkForward,
        log_multi_walkforward_result,
        save_multi_walkforward_outputs,
    )

    config = _prepare_runtime(args)
    if args.source:
        config.data.source = args.source
    end = _parse_date(args.end, date.today())
    start = _parse_date(args.start, end - timedelta(days=max(args.days, 1)))
    if start > end:
        raise SystemExit("--start 不可晚於 --end")

    names = [item.strip() for item in (args.strategies or "").split(",") if item.strip()]
    if not names:
        raise SystemExit("--strategies 至少要有一個策略")

    weights = None
    if args.weights:
        try:
            weights = [float(item) for item in args.weights.split(",") if item.strip()]
        except ValueError as exc:
            raise SystemExit("--weights 格式錯誤，例如 --weights 0.5,0.5") from exc

    wf = config.walkforward
    session = None
    journal = _journal(args)
    try:
        if journal is not None:
            journal.start_run("compare", config.to_summary_dict())
        feed = make_feed(config)
        if config.data.source == "shioaji":
            from .broker.shioaji import ShioajiSession

            session = ShioajiSession(config).connect()
            feed = make_feed(config, api=session)

        runner = MultiWalkForward(
            config,
            feed,
            objective=args.objective or wf.objective,
            min_trades=args.min_trades if args.min_trades is not None else wf.min_trades,
            warmup_days=args.warmup_days if args.warmup_days is not None else wf.warmup_days,
            anchored=args.anchored or wf.anchored,
        )
        try:
            result = runner.run(
                start,
                end,
                is_days=args.is_days or wf.is_days,
                oos_days=args.oos_days or wf.oos_days,
                step_days=args.step_days or wf.step_days,
                strategies=names,
                weights=weights,
            )
        except (ValueError, KeyError) as exc:
            raise SystemExit(f"多策略比較參數錯誤：{exc}") from exc

        print(result.summary_text())

        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_dir = (
            Path(args.output) if args.output else config.reports.dir / f"compare_{stamp}"
        )
        paths = save_multi_walkforward_outputs(result, output_dir)
        if journal is not None:
            log_multi_walkforward_result(journal, result)
        print("輸出檔案：")
        for name, path in paths.items():
            print(f"  - {name}: {path}")
        return 0
    finally:
        if journal is not None:
            journal.close()
        if session is not None:
            session.close()


# ---------------------------------------------------------------------------
# replay（離線重播，不需要任何帳號）
# ---------------------------------------------------------------------------
def cmd_replay(args) -> int:
    from .broker.paper import PaperBroker
    from .contracts import ContractSpec
    from .data.base import DataError, make_feed
    from .data.replay import ReplaySession, bars_to_ticks, merge_ticks
    from .engine.live import LiveEngine
    from .notify import Notifier
    from .risk.manager import RiskManager
    from .strategy import create_strategy

    config = _prepare_runtime(args)
    config.mode = "paper"
    if args.source:
        config.data.source = args.source
    if config.data.source == "shioaji":
        raise SystemExit("replay 不支援 shioaji 資料源（需要登入）；請用 synthetic 或 csv")

    end = _parse_date(args.end, date.today())
    start = _parse_date(args.start, end - timedelta(days=max(args.days, 1)))
    if start > end:
        raise SystemExit("--start 不可晚於 --end")

    feed = make_feed(config)
    ticks_by_symbol = {}
    for symbol_cfg in config.symbols:
        spec = ContractSpec.from_symbol_config(symbol_cfg)
        try:
            frame = feed.load(spec, start, end)
        except DataError as exc:
            print(f"⚠️  {spec.underlying} 略過：{exc}")
            continue
        if frame is None or frame.empty:
            print(f"⚠️  {spec.underlying} 沒有資料")
            continue
        ticks_by_symbol[spec.underlying] = bars_to_ticks(frame, spec)

    ticks = merge_ticks(ticks_by_symbol)
    if not ticks:
        raise SystemExit("沒有可重播的資料")

    session = ReplaySession(ticks, speed=max(args.speed, 0)).start()
    broker = PaperBroker(config.risk.equity, config.costs)
    strategy = create_strategy(config.strategy.name, config.strategy.params)
    if args.stop_mode != "strategy" or args.rr is not None:
        from .strategy.stop_overlay import StopOverlayStrategy

        strategy = StopOverlayStrategy(
            strategy,
            stop_mode=args.stop_mode,
            stop_atr=args.stop_atr,
            swing_bars=args.stop_swing_bars,
            buffer_atr=args.stop_buffer_atr,
            rr=args.rr,
        )
    risk = RiskManager(config.risk)
    journal = _journal(args)
    notifier = Notifier(enabled=args.notify)

    engine = LiveEngine(
        config, session, strategy, risk, broker, journal, notifier,
        status_path=args.status,
    )
    print(
        f"離線重播：{start} ~ {end}，{len(ticks):,} 筆 tick，"
        f"速度 {'最快' if args.speed <= 0 else f'{args.speed:g}x'}｜{config.summary()}"
    )
    try:
        engine.run()
    finally:
        session.stop()
        session.join(timeout=2)

    total = sum(t.net_pnl for t in engine.trades)
    print("-" * 62)
    print(f"重播完成：成交 {len(engine.trades)} 筆，淨損益 {total:,.0f}，"
          f"期末權益 {broker.equity:,.0f}")
    print(f"（此為流程驗證，買賣價為模擬值，數字不代表策略績效）")
    return 0


# ---------------------------------------------------------------------------
# dashboard（本機唯讀監控面板）
# ---------------------------------------------------------------------------
def cmd_dashboard(args) -> int:
    import webbrowser

    from .dashboard import DashboardServer

    config = _prepare_runtime(args)
    try:
        server = DashboardServer(
            host=args.host,
            port=args.port,
            db_path=args.db or "data/journal.sqlite",
            status_path=args.status or "data/status.json",
            log_dir=args.logs or config.logging.dir,
            allow_remote=args.allow_remote,
        )
    except ValueError as exc:
        raise SystemExit(f"無法啟動 dashboard：{exc}") from exc
    print(f"Dashboard: {server.url}")
    print("（唯讀；按 Ctrl+C 停止）")
    if args.open:
        webbrowser.open(server.url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止 dashboard")
    finally:
        server.shutdown()
    return 0


# ---------------------------------------------------------------------------
# download
# ---------------------------------------------------------------------------
def cmd_download(args) -> int:
    from .broker.shioaji import ShioajiSession
    from .data.shioaji_feed import date_chunks, kbars_to_frame
    from .contracts import ContractSpec

    config = _prepare_runtime(args)
    end = _parse_date(args.end, date.today())
    start = _parse_date(args.start, end - timedelta(days=365))
    if start > end:
        raise SystemExit("--start 不可晚於 --end")
    if getattr(args, "symbols", None):
        wanted = {item.strip() for item in args.symbols.split(",") if item.strip()}
        config.symbols = [s for s in config.symbols if s.underlying in wanted]
        if not config.symbols:
            raise SystemExit(f"--symbols 沒有符合的標的：{args.symbols}")
    if getattr(args, "risk_pct", None) is not None:
        config.risk.risk_per_trade_pct = float(args.risk_pct)

    session = ShioajiSession(config).connect()
    try:
        out_dir = Path(config.data.csv_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        for symbol_cfg in config.symbols:
            spec = ContractSpec.from_symbol_config(symbol_cfg)
            resolved = session.resolve(spec)
            contract = session.contract_for(spec)
            frames = []
            for chunk_start, chunk_end in date_chunks(start, end, config.data.shioaji.chunk_days):
                kbars = session.api.kbars(
                    contract=contract,
                    start=chunk_start.isoformat(),
                    end=chunk_end.isoformat(),
                )
                frame = kbars_to_frame(kbars)
                if not frame.empty:
                    frames.append(frame)
            if not frames:
                print(f"⚠️  {spec.underlying} 沒有資料")
                continue
            import pandas as pd

            merged = pd.concat(frames)
            merged = merged[~merged.index.duplicated(keep="last")].sort_index()
            path = out_dir / f"{spec.underlying}.csv"
            if path.exists():
                old = pd.read_csv(path, parse_dates=["ts"], index_col="ts")
                old_index = pd.to_datetime(old.index)
                if old_index.tz is None:
                    old.index = old_index.tz_localize("Asia/Taipei")
                else:
                    old.index = old_index.tz_convert("Asia/Taipei")
                merged = pd.concat([old, merged])
                merged = merged[~merged.index.duplicated(keep="last")].sort_index()
            merged.reset_index().to_csv(path, index=False, encoding="utf-8")
            print(f"✅ {spec.underlying}: {len(merged):,} 根 1 分 K → {path}")
        return 0
    finally:
        session.close()


# ---------------------------------------------------------------------------
# report（日報）
# ---------------------------------------------------------------------------
def cmd_runner(args) -> int:
    import argparse
    from .runner import RunnerLock

    if args.dry_run:
        with RunnerLock(args.lock_file, mode=args.mode):
            print(f"runner dry-run：已取得鎖 {args.lock_file}，模式 {args.mode}")
        return 0

    ns = argparse.Namespace(
        config=getattr(args, "config", None),
        duration=args.duration,
        journal=args.journal,
        no_journal=args.no_journal,
        no_notify=args.no_notify,
        status=args.status,
        lock_file=args.lock_file,
        no_lock=False,
        retry=args.retry,
        confirm_live=args.confirm_live,
        quality_gate=getattr(args, "quality_gate", None),
        quality_min_score=getattr(args, "quality_min_score", None),
    )
    if args.mode == "paper":
        return cmd_paper(ns)
    return cmd_live(ns)


def cmd_report(args) -> int:
    from .reporting import generate_daily_report

    result = generate_daily_report(
        journal_path=args.journal,
        report_date=args.date,
        output_dir=args.output,
    )
    print(result["summary"])
    print(f"已產生：{result['path']}")
    print(f"report_id：{result['report_id']}")
    return 0


# ---------------------------------------------------------------------------
# quality（資料品質）
# ---------------------------------------------------------------------------
def cmd_quality(args) -> int:
    from .quality import check_csv
    from .storage import TradeJournal

    path = Path(args.path) if args.path else Path(args.csv_dir) / f"{args.symbol}.csv"
    if not path.exists():
        raise SystemExit(f"找不到資料檔：{path}")
    report = check_csv(
        path,
        symbol=args.symbol,
        start=args.start,
        end=args.end,
        interval_min=args.interval,
    )
    print(f"資料品質：{report.symbol}｜來源 {report.source}")
    print(f"  分數：{report.score:.1f} / 100")
    print(f"  筆數：{report.rows}（預期 {report.expected_bars}，缺 {report.missing_bars}）")
    print(
        f"  重複 {report.duplicates}｜無效 OHLC {report.invalid_ohlc}｜"
        f"零成交量 {report.zero_volume}｜斷層 {report.gaps}"
    )
    print(f"  期間：{report.first_ts} ~ {report.last_ts}")
    if report.warnings:
        print("  警示：")
        for warning in report.warnings:
            print(f"    - {warning}")
    if args.gate and report.score < args.min_score:
        raise SystemExit(
            f"資料品質 {report.score:.1f} < 門檻 {args.min_score:.1f}，gate 失敗"
        )
    if args.journal:
        journal = TradeJournal(args.journal)
        try:
            journal.log_data_quality(report)
        finally:
            journal.close()
        print(f"已寫入 journal：{args.journal}")
    if args.json:
        print(report.to_dict())
    return 0


# ---------------------------------------------------------------------------
# attribution（交易歸因分析）
# ---------------------------------------------------------------------------
def cmd_attribution(args) -> int:
    from .attribution import analyze_trades, format_report, load_trades, save_result

    trades = load_trades(args.trades)
    result = analyze_trades(
        trades,
        data_dir=args.data_dir,
        reversal_bars=args.reversal_bars,
    )
    print(format_report(result))
    default_name = f"{Path(args.trades).parent.name}_{Path(args.trades).stem}"
    output = Path(args.output or (Path("reports") / "analysis" / default_name))
    paths = save_result(result, output)
    print()
    print(f"已輸出：{output}")
    for label, path in paths.items():
        print(f"  - {label}: {path}")
    return 0


# ---------------------------------------------------------------------------
# probe（唯讀檢查 Shioaji 帳戶與資料權限）
# ---------------------------------------------------------------------------
def cmd_probe(args) -> int:
    from .probe import format_probe, run_probe
    from .security import redact_secrets

    config = _prepare_runtime(args)
    config.shioaji.simulation = args.mode == "simulation"
    try:
        report = run_probe(config, simulation=config.shioaji.simulation)
    except Exception as exc:
        message = redact_secrets(
            f"{type(exc).__name__}: {exc}",
            config.shioaji.api_key,
            config.shioaji.secret_key,
        )
        raise SystemExit(f"probe 失敗：{message}") from exc
    print(format_probe(report))
    return 0


# ---------------------------------------------------------------------------
# doctor / contracts / strategies
# ---------------------------------------------------------------------------
def cmd_doctor(args) -> int:
    _load_dotenv()
    ok = True
    print("環境檢查")
    print("-" * 50)

    print(f"Python: {sys.version.split()[0]}")
    if sys.version_info < (3, 9):
        print("  ❌ 需要 Python 3.9 以上")
        ok = False

    packages = [
        ("pandas", "pandas"),
        ("numpy", "numpy"),
        ("yaml", "PyYAML"),
        ("shioaji", "shioaji"),
        ("dotenv", "python-dotenv"),
    ]
    for module_name, package_name in packages:
        try:
            module = __import__(module_name)
            version = getattr(module, "__version__", None)
            if not version:
                try:
                    from importlib.metadata import version as pkg_version

                    version = pkg_version(package_name)
                except Exception:  # pragma: no cover
                    version = "?"
            print(f"  ✅ {package_name:14s} {version}")
        except ImportError:
            print(f"  ⚠️  {package_name:14s} 未安裝")
            if package_name in ("pandas", "numpy", "PyYAML"):
                ok = False

    try:
        config = Config.load(args.config)
        print(f"  ✅ 設定檔 {args.config}")
        print(f"      {config.summary()}")
        print(f"  資料源：{config.data.source}")
        print(f"  模式：{config.mode}")
    except Exception as exc:
        print(f"  ❌ 設定檔：{exc}")
        return 1

    shioaji_cfg = config.shioaji
    for label, value in (
        (shioaji_cfg.api_key_env, shioaji_cfg.api_key),
        (shioaji_cfg.secret_key_env, shioaji_cfg.secret_key),
    ):
        print(f"  {'✅' if value else '⚠️ '} 環境變數 {label}: {'已設定' if value else '未設定'}")
    if shioaji_cfg.production:
        ca_ok = bool(shioaji_cfg.ca_path) and Path(shioaji_cfg.ca_path).exists()
        print(f"  {'✅' if ca_ok else '❌'} CA 憑證：{shioaji_cfg.ca_path or '未設定'}")
        ok = ok and ca_ok
    print(f"  {'✅' if os.environ.get('ENABLE_LIVE_TRADING','').lower()=='true' else 'ℹ️ '} "
          "ENABLE_LIVE_TRADING 實盤總開關")
    print("-" * 50)
    print("結果：" + ("可以開始使用 ✅" if ok else "請先修正上述問題 ❌"))
    return 0 if ok else 1


def cmd_contracts(args) -> int:
    from .broker.shioaji import ShioajiSession
    from .contracts import ContractSpec

    config = _prepare_runtime(args)
    session = ShioajiSession(config).connect()
    try:
        for symbol_cfg in config.symbols:
            spec = ContractSpec.from_symbol_config(symbol_cfg)
            resolved = session.resolve(spec)
            contract = session.contract_for(spec)
            print(
                f"{resolved.underlying:>6}  商品 {resolved.product or '?':>4}  "
                f"代碼 {getattr(contract, 'code', '?'):>8}  "
                f"乘數 {resolved.multiplier:>6.0f}  "
                f"tick {resolved.tick or spec.tick_for(1000):>4}  "
                f"到期 {resolved.last_trading_date}"
            )
        return 0
    finally:
        session.close()


def cmd_strategies(args) -> int:
    from .strategy import list_strategies

    print("可用策略：")
    for name, params in list_strategies().items():
        print(f"- {name}: {params}")
    return 0


# ---------------------------------------------------------------------------
# lookahead-gate（前視檢查）
# ---------------------------------------------------------------------------
def cmd_lookahead_gate(args) -> int:
    import inspect

    from .lookahead_gate import checklist, scan_source

    if args.checklist:
        print("前視檢查清單（回測接受前逐項勾）：")
        for item in checklist():
            print(f"  {item}")
        return 0

    if args.file:
        path = Path(args.file)
        if not path.exists():
            raise SystemExit(f"找不到檔案：{path}")
        source = path.read_text(encoding="utf-8")
        label = str(path)
    elif args.strategy:
        try:
            from importlib import import_module

            module = import_module(f"tw_futures.strategy.{args.strategy}")
        except ImportError as exc:
            raise SystemExit(f"找不到策略模組 {args.strategy}：{exc}") from exc
        source = inspect.getsource(module)
        label = f"策略 {args.strategy}"
    else:
        raise SystemExit("請提供 --file 或 --strategy（或 --checklist 列出清單）")

    violations = scan_source(source)
    errors = [v for v in violations if v.severity == "error"]
    warnings = [v for v in violations if v.severity == "warning"]
    print(f"前視檢查：{label}")
    if errors:
        print(f"❌ 發現 {len(errors)} 個「確定前視」違規（阻擋）：")
        for v in errors:
            print(f"  {v}")
        print("（前視 = 回測引用了決策當下不存在的資料，績效不可信）")
        return 1
    if warnings:
        print(f"⚠️  發現 {len(warnings)} 個「需人工確認」的警告：")
        for v in warnings:
            print(f"  {v}")
    if not errors and not warnings:
        print("✅ 無前視違規")
    else:
        print("✅ 無「確定前視」違規（警告需人工確認，不自動阻擋）")
    return 0


# ---------------------------------------------------------------------------
# argparse
# ---------------------------------------------------------------------------
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tw-futures",
        description="台灣股票期貨自動交易系統（永豐 Shioaji）",
    )
    parser.add_argument("--config", default="config/config.yaml", help="設定檔路徑")
    sub = parser.add_subparsers(dest="command", required=True)

    p_backtest = sub.add_parser("backtest", help="回測")
    p_backtest.add_argument("--start", help="開始日期 YYYY-MM-DD")
    p_backtest.add_argument("--end", help="結束日期 YYYY-MM-DD")
    p_backtest.add_argument("--days", type=int, default=60, help="未指定 start 時回看天數")
    p_backtest.add_argument("--source", choices=["synthetic", "csv", "shioaji"], help="覆寫資料源")
    p_backtest.add_argument("--strategy", help="覆寫策略名稱（例如 pbd_inspired）")
    p_backtest.add_argument("--interval", type=int, help="覆寫 K 線週期（分鐘）")
    p_backtest.add_argument("--symbols", help="只回測指定標的，例如 2330 或 2330,2317")
    p_backtest.add_argument(
        "--risk-pct", type=float,
        help="覆寫單筆風險比例（0.01=1%%；多標的組合建議 0.01/N）",
    )
    p_backtest.add_argument(
        "--stop-mode", choices=["strategy", "atr", "swing", "va"], default="strategy",
        help="停損模式（預設沿用策略）",
    )
    p_backtest.add_argument("--stop-atr", type=float, default=2.0, help="atr 模式的 ATR 倍數")
    p_backtest.add_argument("--stop-swing-bars", type=int, default=20, help="swing 模式的回看根數")
    p_backtest.add_argument("--stop-buffer-atr", type=float, default=0.25, help="swing/va 的 ATR buffer")
    p_backtest.add_argument("--rr", type=float, help="覆寫風險報酬比（停利 = 停損 × rr）")
    p_backtest.add_argument("--quality-gate", dest="quality_gate", action="store_true", default=None,
                            help="啟用資料品質 gate（預設依 config）")
    p_backtest.add_argument("--no-quality-gate", dest="quality_gate", action="store_false",
                            help="略過資料品質 gate")
    p_backtest.add_argument("--quality-min-score", type=float, default=None)
    p_backtest.add_argument("--output", help="輸出資料夾")
    p_backtest.add_argument("--journal", default="data/journal.sqlite", help="SQLite 交易日誌路徑")
    p_backtest.add_argument("--no-journal", action="store_true", help="不寫交易日誌")
    p_backtest.set_defaults(func=cmd_backtest)

    p_paper = sub.add_parser("paper", help="模擬交易（接 Shioaji 行情，不下真單）")
    p_paper.add_argument("--duration", type=int, default=None, help="執行秒數（預設持續執行）")
    p_paper.add_argument("--journal", default="data/journal.sqlite")
    p_paper.add_argument("--no-journal", action="store_true")
    p_paper.add_argument("--no-notify", action="store_true", help="關閉 Telegram 通知")
    p_paper.add_argument("--status", default="data/status.json", help="即時狀態 JSON 路徑")
    p_paper.add_argument("--lock-file", default="data/runner.lock")
    p_paper.add_argument("--no-lock", action="store_true")
    p_paper.add_argument("--retry", type=int, default=1)
    p_paper.add_argument("--quality-gate", dest="quality_gate", action="store_true", default=None)
    p_paper.add_argument("--no-quality-gate", dest="quality_gate", action="store_false")
    p_paper.add_argument("--quality-min-score", type=float, default=None)
    p_paper.set_defaults(func=cmd_paper)

    p_live = sub.add_parser("live", help="實盤交易（預設 Shioaji 模擬環境）")
    p_live.add_argument("--duration", type=int, default=None, help="執行秒數")
    p_live.add_argument("--confirm-live", action="store_true", help="確認實盤（正式環境必要）")
    p_live.add_argument("--journal", default="data/journal.sqlite")
    p_live.add_argument("--no-journal", action="store_true")
    p_live.add_argument("--no-notify", action="store_true")
    p_live.add_argument("--status", default="data/status.json", help="即時狀態 JSON 路徑")
    p_live.add_argument("--lock-file", default="data/runner.lock")
    p_live.add_argument("--no-lock", action="store_true")
    p_live.add_argument("--retry", type=int, default=1)
    p_live.add_argument("--quality-gate", dest="quality_gate", action="store_true", default=None)
    p_live.add_argument("--no-quality-gate", dest="quality_gate", action="store_false")
    p_live.add_argument("--quality-min-score", type=float, default=None)
    p_live.set_defaults(func=cmd_live)

    p_compare = sub.add_parser(
        "compare", help="多策略 Walk-forward 比較（相關性 + 組合）"
    )
    p_compare.add_argument("--start", help="開始日期 YYYY-MM-DD")
    p_compare.add_argument("--end", help="結束日期 YYYY-MM-DD")
    p_compare.add_argument("--days", type=int, default=160, help="未指定 start 時回看天數")
    p_compare.add_argument("--is-days", type=int, help="樣本內天數")
    p_compare.add_argument("--oos-days", type=int, help="樣本外天數")
    p_compare.add_argument("--step-days", type=int, help="滾動步進天數")
    p_compare.add_argument(
        "--objective",
        choices=["sharpe", "sortino", "calmar", "total_return", "profit_factor", "expectancy", "net_profit"],
        help="參數選擇目標",
    )
    p_compare.add_argument("--min-trades", type=int, help="樣本內最低交易筆數")
    p_compare.add_argument("--warmup-days", type=int, help="每窗暖機天數")
    p_compare.add_argument("--anchored", action="store_true", help="使用 anchored walk-forward")
    p_compare.add_argument(
        "--strategies",
        default="ma_cross,mean_reversion",
        help="以逗號分隔的策略名稱（預設 ma_cross,mean_reversion）",
    )
    p_compare.add_argument(
        "--weights", help="以逗號分隔的權重（預設等權），例如 0.6,0.4"
    )
    p_compare.add_argument("--source", choices=["synthetic", "csv", "shioaji"], help="覆寫資料源")
    p_compare.add_argument("--output", help="輸出資料夾")
    p_compare.add_argument("--journal", default="data/journal.sqlite", help="SQLite 交易日誌路徑")
    p_compare.add_argument("--no-journal", action="store_true", help="不寫交易日誌")
    p_compare.set_defaults(func=cmd_compare)

    p_wf = sub.add_parser(
        "walkforward", help="Walk-forward 分析：樣本內找參數、樣本外驗證"
    )
    p_wf.add_argument("--start", help="開始日期 YYYY-MM-DD")
    p_wf.add_argument("--end", help="結束日期 YYYY-MM-DD")
    p_wf.add_argument("--days", type=int, default=120, help="未指定 start 時回看天數")
    p_wf.add_argument("--is-days", type=int, help="樣本內天數（覆寫設定檔）")
    p_wf.add_argument("--oos-days", type=int, help="樣本外天數")
    p_wf.add_argument("--step-days", type=int, help="滾動步進天數")
    p_wf.add_argument(
        "--objective",
        choices=["sharpe", "sortino", "calmar", "total_return", "profit_factor", "expectancy", "net_profit"],
        help="參數選擇目標",
    )
    p_wf.add_argument("--min-trades", type=int, help="樣本內最低交易筆數")
    p_wf.add_argument("--warmup-days", type=int, help="每窗暖機天數")
    p_wf.add_argument("--anchored", action="store_true", help="使用 anchored walk-forward")
    p_wf.add_argument(
        "--grid", action="append", help="參數網格，例如 --grid fast=5,10,20"
    )
    p_wf.add_argument("--source", choices=["synthetic", "csv", "shioaji"], help="覆寫資料源")
    p_wf.add_argument("--output", help="輸出資料夾")
    p_wf.add_argument("--journal", default="data/journal.sqlite", help="SQLite 交易日誌路徑")
    p_wf.add_argument("--no-journal", action="store_true", help="不寫交易日誌")
    p_wf.set_defaults(func=cmd_walkforward)

    p_replay = sub.add_parser(
        "replay", help="離線重播歷史 K 線，驗證 paper/live 引擎（不需帳號）"
    )
    p_replay.add_argument("--start", help="開始日期 YYYY-MM-DD")
    p_replay.add_argument("--end", help="結束日期 YYYY-MM-DD")
    p_replay.add_argument("--days", type=int, default=5, help="未指定 start 時回看天數")
    p_replay.add_argument("--source", choices=["synthetic", "csv"], help="資料源")
    p_replay.add_argument("--speed", type=float, default=0, help="重播倍速（0=最快）")
    p_replay.add_argument("--journal", default="data/journal.sqlite")
    p_replay.add_argument("--no-journal", action="store_true")
    p_replay.add_argument("--notify", action="store_true", help="發送 Telegram 通知")
    p_replay.add_argument("--status", default="data/status.json", help="即時狀態 JSON 路徑")
    p_replay.set_defaults(func=cmd_replay)

    p_download = sub.add_parser("download", help="下載 Shioaji 歷史 1 分 K 到 CSV")
    p_download.add_argument("--start", help="開始日期 YYYY-MM-DD")
    p_download.add_argument("--end", help="結束日期 YYYY-MM-DD")
    p_download.add_argument("--symbols", help="只下載指定標的，例如 2330")
    p_download.set_defaults(func=cmd_download)

    p_dash = sub.add_parser("dashboard", help="本機唯讀監控面板（交易過程 / 訊息）")
    p_dash.add_argument("--host", default="127.0.0.1", help="綁定位址（預設只綁本機）")
    p_dash.add_argument("--port", type=int, default=8787, help="連接埠")
    p_dash.add_argument("--db", help="SQLite 交易日誌路徑")
    p_dash.add_argument("--status", help="即時狀態 JSON 路徑")
    p_dash.add_argument("--logs", help="log 目錄")
    p_dash.add_argument("--open", action="store_true", help="啟動後自動開啟瀏覽器")
    p_dash.add_argument(
        "--allow-remote",
        action="store_true",
        help="允許綁定非 127.0.0.1 位址（沒有登入機制，請自行確保安全）",
    )
    p_dash.set_defaults(func=cmd_dashboard)

    p_runner = sub.add_parser("runner", help="受鎖保護的 paper/live 啟動器（避免重複執行）")
    p_runner.add_argument("--mode", choices=["paper", "live"], default="paper")
    p_runner.add_argument("--duration", type=int, default=None)
    p_runner.add_argument("--retry", type=int, default=3)
    p_runner.add_argument("--lock-file", default="data/runner.lock")
    p_runner.add_argument("--dry-run", action="store_true", help="只取得鎖並顯示，不啟動交易")
    p_runner.add_argument("--journal", default="data/journal.sqlite")
    p_runner.add_argument("--no-journal", action="store_true")
    p_runner.add_argument("--no-notify", action="store_true")
    p_runner.add_argument("--status", default="data/status.json")
    p_runner.add_argument("--confirm-live", action="store_true")
    p_runner.add_argument("--quality-gate", dest="quality_gate", action="store_true", default=None)
    p_runner.add_argument("--no-quality-gate", dest="quality_gate", action="store_false")
    p_runner.add_argument("--quality-min-score", type=float, default=None)
    p_runner.set_defaults(func=cmd_runner)

    p_report = sub.add_parser("report", help="產生當日交易報告（Markdown + journal）")
    p_report.add_argument("--date", help="報告日期 YYYY-MM-DD（預設今天）")
    p_report.add_argument("--journal", default="data/journal.sqlite")
    p_report.add_argument("--output", default="reports/daily")
    p_report.set_defaults(func=cmd_report)

    p_quality = sub.add_parser("quality", help="資料品質檢查（缺 bar/重複/斷層/零量）")
    p_quality.add_argument("--symbol", default="2330")
    p_quality.add_argument("--path", help="直接指定 CSV 路徑")
    p_quality.add_argument("--csv-dir", default="data/bars")
    p_quality.add_argument("--start")
    p_quality.add_argument("--end")
    p_quality.add_argument("--interval", type=int, default=1)
    p_quality.add_argument("--journal", default="data/journal.sqlite")
    p_quality.add_argument("--json", action="store_true")
    p_quality.add_argument("--gate", action="store_true", help="低於門檻時 exit 1")
    p_quality.add_argument("--min-score", type=float, default=70.0)
    p_quality.set_defaults(func=cmd_quality)

    p_attr = sub.add_parser(
        "attribution", help="交易歸因分析（時段/趨勢/停損/MAE-MFE）"
    )
    p_attr.add_argument("--trades", required=True, help="回測輸出的 trades.csv")
    p_attr.add_argument("--data-dir", default="data/bars", help="1 分 K CSV 目錄")
    p_attr.add_argument("--reversal-bars", type=int, default=6, help="停損後觀察幾根 5 分 K")
    p_attr.add_argument("--output", help="輸出資料夾")
    p_attr.set_defaults(func=cmd_attribution)

    p_probe = sub.add_parser(
        "probe", help="唯讀檢查 Shioaji 登入、帳戶與個股/期貨資料權限（不下單）"
    )
    p_probe.add_argument(
        "--mode",
        choices=["simulation", "production"],
        default="simulation",
        help="登入環境（預設 simulation；只讀資料，不會下單）",
    )
    p_probe.set_defaults(func=cmd_probe)

    p_doctor = sub.add_parser("doctor", help="環境/設定檢查")
    p_doctor.set_defaults(func=cmd_doctor)

    p_contracts = sub.add_parser("contracts", help="查詢並解析股票期貨契約（需登入）")
    p_contracts.set_defaults(func=cmd_contracts)

    p_strategies = sub.add_parser("strategies", help="列出可用策略")
    p_strategies.set_defaults(func=cmd_strategies)

    p_lookahead = sub.add_parser(
        "lookahead-gate",
        help="前視檢查（偵測 shift(-N)/idxmin/rolling極值 等前視模式）",
    )
    p_lookahead.add_argument("--file", help="要掃描的 Python 腳本路徑")
    p_lookahead.add_argument("--strategy", help="要掃描的註冊策略名稱（例如 ma_cross）")
    p_lookahead.add_argument("--checklist", action="store_true", help="列出人工檢查清單")
    p_lookahead.set_defaults(func=cmd_lookahead_gate)

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except ConfigError as exc:
        print(f"設定錯誤：{exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("已中止", file=sys.stderr)
        return 130
    except Exception as exc:
        # 券商/資料/網路錯誤：不要吐出整段 traceback，給使用者可讀訊息
        from .broker.base import BrokerError
        from .data.base import DataError

        if isinstance(exc, (BrokerError, DataError, OSError)):
            print(f"執行失敗：{exc}", file=sys.stderr)
            return 1
        raise


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
