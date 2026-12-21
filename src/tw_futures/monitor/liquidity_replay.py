"""Offline-only near/next liquidity replay; no broker, services or position files.

DEPRECATED (2026-12-21): `replay()` 由 `scripts/replay_multi_leg.py` 取代（走簿成交模型，
比較全微型 vs 混合）。`decode_frame` 仍被 `tests/test_readonly_capture.py` 使用，保留。
"""
from collections import Counter, defaultdict, deque
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from statistics import median

from .executable import (
    MAX_AGE_SEC, MAX_SKEW_SEC, MAX_WIDTH_BP, QTY, TAIPEI, Contract, aware, evaluate, sgx_inputs,
)


@dataclass(frozen=True)
class Window:
    trading_day: date
    start: datetime
    end: datetime


@dataclass(frozen=True)
class Calendar:
    """Complete, externally verified overlap schedule for TXF and MTWN."""
    through: date
    windows: tuple[Window, ...]

    def __post_init__(self):
        previous = None
        for w in self.windows:
            if w.start.utcoffset() is None or w.end.utcoffset() is None or w.end <= w.start or w.trading_day > self.through:
                raise ValueError("invalid common session window")
            if previous and (w.start < previous.end or w.trading_day < previous.trading_day):
                raise ValueError("unsorted or overlapping session windows")
            previous = w

    def at(self, ts):
        return next((w for w in self.windows if w.start <= ts < w.end), None)

    def full_days_before(self, window, expiry):
        # Exclude both the current trading day and the expiry date; do not count split sessions twice.
        limit = expiry.astimezone(TAIPEI).date()
        if self.through < limit:
            return ()
        starts = {}
        for w in self.windows:
            if window.trading_day < w.trading_day < limit and w.end <= expiry:
                starts.setdefault(w.trading_day, w.start)
        return tuple(starts.values())


@dataclass(frozen=True)
class Frame:
    now: datetime
    contracts: tuple[Contract, ...]
    books: dict
    baselines: dict
    fx: float | None


def decode_frame(row):
    """Use the same MTWN depth contract as the monitor; TXF has its own source."""
    from .executable import Book
    from .shioaji_quote import monthly_txf
    from types import SimpleNamespace

    ts = aware(row["ts"])
    if row.get("txf_source") != "taifex_exchange_depth":
        raise ValueError("TXF historical exchange depth required")
    sgx, books = sgx_inputs(row["mtwn"], ts)
    txf = []
    for item in row["txf"]:
        code = item["code"]
        expiry = aware(item["expiry"])
        vendor = SimpleNamespace(code=code, delivery_month=item["month"],
                                 delivery_date=expiry.astimezone(TAIPEI).date().isoformat())
        contract = monthly_txf([vendor]).get(code)
        if contract is None or contract[0].expiry != expiry or any(c.code == code for c in txf):
            raise ValueError("invalid or duplicate TXF monthly contract")
        txf.append(contract[0])
        b = item.get("depth")
        if b is not None:
            if type(b["bid_size"]) is not int or type(b["ask_size"]) is not int:
                raise ValueError("TXF depth size must be integer")
            books[code] = Book(aware(b["ts"]), float(b["bid"]), float(b["ask"]), b["bid_size"], b["ask_size"])
    fx_age = (ts.astimezone(TAIPEI).date() - date.fromisoformat(row["fx_asof"])).days
    return Frame(ts, (*txf, *sgx), books, row["baselines"], float(row["fx"]) if 0 <= fx_age <= 4 else None)


def replay(frames, calendar, *, min_days, exit_days=2, hold_days=5, allow_cross_month=False):
    """Single-position replay. Session/depth assumptions never guarantee a fill."""
    if not 0 < exit_days < min_days or not 0 < hold_days <= min_days:
        raise ValueError("invalid holding/exit window")
    pos, last, current_window, deadline, held_expiry = {"state": "flat"}, None, None, None, None
    history = defaultdict(deque)
    counts, days_hist, entries = Counter(), Counter(), []
    timed_out, expiry_missed = False, False
    for frame in frames:
        now = frame.now
        if last is not None and now <= last:
            raise ValueError("replay frames must be strictly increasing")
        last = now
        if held_expiry is not None and now >= held_expiry and not expiry_missed:
            counts["held_past_expiry"] += 1
            entries[-1]["missed_expiry"] = True
            expiry_missed = True
        window = calendar.at(now)
        if window is None:
            continue
        if current_window != window:
            history.clear()
            current_window = window
        counts["joint_session_frames"] += 1
        for c in frame.contracts:
            b = frame.books.get(c.code)
            h = history[c.code]
            while h and now - h[0][0] > timedelta(seconds=60):
                h.popleft()
            # Observe distinct, fresh exchange updates, not repeated polls of the same quote.
            if b is None or not 0 <= (now - b.ts).total_seconds() <= MAX_AGE_SEC or (h and b.ts <= h[-1][1]):
                continue
            if not 0 < b.bid <= b.ask < float("inf"):
                h.append((now, b.ts, 0, float("inf")))
                continue
            qty = min(b.bid_size, b.ask_size) / QTY[c.root]
            width = (b.ask - b.bid) / (b.ask + b.bid) * 2e4 / MAX_WIDTH_BP[c.root]
            h.append((now, b.ts, qty, width))
            counts[f"{c.root}_depth_updates"] += 1

        deadlines = {}
        def choose(pairs):
            ranks = {}
            for a, b in pairs:
                if a.month != b.month and not allow_cross_month:
                    continue
                if calendar.through < max(c.expiry.astimezone(TAIPEI).date() for c in (a, b)):
                    continue
                starts = calendar.full_days_before(window, min(a.expiry, b.expiry))
                if len(starts) < min_days:
                    continue
                trails = [history[c.code] for c in (a, b)]
                if any(len(h) < 3 or (h[-1][1] - h[0][1]).total_seconds() < 20 for h in trails):
                    continue
                if abs((frame.books[a.code].ts - frame.books[b.code].ts).total_seconds()) > MAX_SKEW_SEC:
                    continue
                if any(sum(q >= 1 and w <= 1 for _, _, q, w in h) * 5 < len(h) * 4 for h in trails):
                    continue
                qty = min(median(q for _, _, q, _ in h) for h in trails)
                width = max(median(w for _, _, _, w in h) for h in trails)
                ranks[a, b] = (-qty, width, a.month != b.month, max(a.month, b.month), a.code, b.code)
                deadlines[a.code, b.code] = (min(starts[hold_days - 1], starts[-exit_days]), len(starts))
            if not ranks:
                return None
            return min(ranks, key=ranks.get)

        force_exit = deadline is not None and now >= deadline
        if force_exit:
            counts["timed_exit_frames"] += 1
        check, action = evaluate(frame.contracts, frame.books, frame.baselines, pos, frame.fx, now,
                                 entry_z=2, exit_reversion=1.5, stop_pct=.03, pair_selector=choose,
                                 force_exit=force_exit)
        if check["status"] == "blocked":
            counts[check["reason"]] += 1
        elif pos["state"] == "flat":
            counts["signal_eligible_frames"] += 1
            days_hist[deadlines[tuple(check["pair"])][1]] += 1
        if action is None:
            if force_exit:
                counts["timed_exit_unfilled_frames"] += 1
                timed_out = True
            continue
        decision, fill = action
        counts[decision.reason] += 1
        if decision.state != "flat":
            deadline, days = deadlines[tuple(check["pair"])]
            pos = {"state": decision.state, "entry": fill}
            held_expiry = min(c.expiry for c in frame.contracts if c.code in check["pair"])
            entries.append({"at": now.isoformat(), "pair": check["pair"], "full_days_left": days,
                            "exit_from": deadline.isoformat(), "first_expiry": held_expiry.isoformat(), "closed_at": None})
        else:
            pos = {"state": "flat"}
            entries[-1].update(closed_at=now.isoformat(), exit=decision.reason, exit_waited=timed_out)
            deadline, held_expiry, timed_out, expiry_missed = None, None, False, False
    return {"min_full_days": min_days, "reserved_exit_days": exit_days, "max_hold_days": hold_days,
            "counts": dict(counts), "entry_eligible_frames_by_days_left": dict(days_hist),
            "open_at_end": pos["state"] != "flat", "trades": entries}
