"""Exact-contract, fail-closed PAPER signal policy. Does not dispatch orders."""
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from math import isfinite

from .signal import Decision, compute_spread, decide_signal

TAIPEI = timezone(timedelta(hours=8))
# PAPER 最小規模（混合拆分）：1 TXF : 1 TWN(大) + 8 MTWN(微) = 18 微等效。
# 實際保證金口數動態決定，屬 LIVE 交易邏輯，與 PAPER 分開。
QTY = {"TXF": 1, "TWN": 1, "MTWN": 8}
QTY_ALL_MICRO = {"TXF": 1, "MTWN": 18}  # 舊 L1 replay（全微型）
MAX_WIDTH_BP = {"TXF": 2.0, "TWN": 5.0, "MTWN": 5.0}
MAX_AGE_SEC = 10
MAX_SKEW_SEC = 3
ROLL_CUTOFF = timedelta(hours=24)
BASELINE_METHOD = "exact_pair_daily_close_w10_shift1_fx025"  # 保留供舊 replay 測試引用
POLICY = "exact_month_l1_v1"


@dataclass(frozen=True)
class Contract:
    root: str
    code: str
    month: str
    expiry: datetime


@dataclass(frozen=True)
class Book:
    ts: datetime
    bid: float
    ask: float
    bid_size: int
    ask_size: int


def aware(value):
    ts = datetime.fromisoformat(value)
    if ts.utcoffset() is None:
        raise ValueError("timestamp requires explicit UTC offset")
    return ts


def active_months(contracts, root, now):
    """Pick first two *listed* months; missing depth never promotes a third month."""
    items = sorted((c for c in contracts if c.root == root and c.expiry > now), key=lambda c: c.month)
    if len({c.month for c in items}) != len(items) or len({c.code for c in items}) != len(items):
        raise ValueError("ambiguous contract metadata")
    return items[:2]


def sgx_inputs(bundle, now, root="MTWN"):
    """Read verified upstream SGX depth for ``root`` (TWN or MTWN).  Defaults to
    MTWN for the legacy L1 replay; the live signal passes ``root="TWN"``."""
    if bundle.get("schema_version") != 1 or bundle.get("source") != "sgx_mdc_exchange_depth":
        raise ValueError(f"{root} exchange depth unavailable")
    if not 0 <= (now - aware(bundle["published_at"])).total_seconds() <= MAX_AGE_SEC:
        raise ValueError(f"{root} depth snapshot expired")
    contracts, books = [], {}
    for row in bundle["contracts"]:
        month, code = row["month"], row["code"]
        expiry = aware(row["expiry"])
        if (len(month) != 6 or date.fromisoformat(f"{month[:4]}-{month[4:]}-01").strftime("%Y%m") != month
                or code != f"{root}.{month[2:]}" or expiry.astimezone(TAIPEI).strftime("%Y%m") != month):
            raise ValueError(f"invalid {root} contract metadata")
        contracts.append(Contract(root, code, month, expiry))
        b = row.get("depth")
        if b is not None:
            if type(b["bid_size"]) is not int or type(b["ask_size"]) is not int:
                raise ValueError(f"invalid {root} depth size")
            ts = aware(b["ts"])
            if ts > aware(bundle["published_at"]) or code in books:
                raise ValueError("invalid depth timestamp or duplicate contract")
            books[code] = Book(ts, float(b["bid"]), float(b["ask"]), b["bid_size"], b["ask_size"])
    active_months(contracts, root, now)  # reject duplicates even when managing a held pair
    return contracts, books


def baseline(stats, now):
    """Validate the TXF×TWN display baseline (asof/mean/std).

    The 6-year rolling mean/std is stable; allow up to 30 days so a short
    backfill gap does not silently block the signal."""
    asof = date.fromisoformat(stats["asof"])
    if not 1 <= (now.astimezone(TAIPEI).date() - asof).days <= 30:
        raise ValueError("baseline is stale or uses current/future data")
    mean, std = float(stats["mean"]), float(stats["std"])
    if not isfinite(mean) or not isfinite(std) or std <= 0:
        raise ValueError("invalid baseline statistics")
    return stats


def evaluate(contracts, books, baseline_stats, pos, fx, now, *, entry_z, exit_reversion, stop_pct,
             pair_selector=None, force_exit=False):
    result = {"policy": POLICY, "mode": "PAPER", "status": "blocked", "pair": None, "sides": {}}

    def blocked(reason):
        return {**result, "reason": reason}, None

    state, entry = pos["state"], pos.get("entry") or {}
    held = state != "flat"
    if not fx or not isfinite(fx) or fx <= 0:
        return blocked("fx_unavailable")

    def valid(c):
        b = books.get(c.code)
        return (b is not None and 0 <= (now - b.ts).total_seconds() <= MAX_AGE_SEC
                and isfinite(b.bid) and isfinite(b.ask) and 0 < b.bid <= b.ask)

    def liquid(c):
        b = books[c.code]
        return (min(b.bid_size, b.ask_size) >= QTY[c.root]
                and (b.ask - b.bid) / ((b.ask + b.bid) / 2) * 1e4 <= MAX_WIDTH_BP[c.root])

    def synchronized(a, b):
        return abs((books[a.code].ts - books[b.code].ts).total_seconds()) <= MAX_SKEW_SEC

    if held:
        if entry.get("policy") != POLICY or not all(entry.get(k) is not None for k in ("txf_code", "twn_code", "z", "spread")):
            return blocked("legacy_position_requires_reconciliation")
        result["pair"] = [entry["txf_code"], entry["twn_code"]]
        a = next((c for c in contracts if c.root == "TXF" and c.code == entry["txf_code"] and c.expiry > now), None)
        b = next((c for c in contracts if c.root == "TWN" and c.code == entry["twn_code"] and c.expiry > now), None)
        # 換月（2026-12-30）：entry 契約已到期 → 改找該根的 active 近月，避免 b=None 崩潰
        if a is None or b is None:
            if a is None:
                aa = active_months(contracts, "TXF", now)
                a = aa[0] if aa else None
            if b is None:
                bb = active_months(contracts, "TWN", now)
                b = bb[0] if bb else None
            if a is not None and b is not None:
                result["pair"] = [a.code, b.code]
        if a is None or b is None:
            return blocked("held_contract_depth_unavailable")
        c = next((c for c in contracts if c.root == "MTWN" and c.month == b.month and c.expiry > now), None)
        if c is None or not valid(a) or not valid(b) or not valid(c) or not synchronized(a, b):
            return blocked("held_contract_depth_unavailable")
        # 出場用「即時 Z」（load_baseline 滾動），與回測一致、快進快出（2026-12-31 定案）
        try:
            stats = baseline(baseline_stats, now)
        except (TypeError, ValueError, KeyError):
            return blocked("exact_pair_baseline_unavailable")
    else:
        aa, bb, cc = (active_months(contracts, root, now) for root in ("TXF", "TWN", "MTWN"))
        if min(len(aa), len(bb)) < 2 or len(cc) < 2:
            return blocked("near_next_metadata_unavailable")
        result["candidates"] = [[c.code for c in aa], [c.code for c in bb]]
        mtwn_by_month = {c.month: c for c in cc}
        def mixed_ok(b):
            c = mtwn_by_month.get(b.month)
            return c is not None and valid(c) and liquid(c) and synchronized(b, c)
        pairs = [(a, b) for a in aa for b in bb if min(a.expiry, b.expiry) - now > ROLL_CUTOFF
                 and valid(a) and valid(b) and liquid(a) and liquid(b) and synchronized(a, b)
                 and mixed_ok(b)]
        if not pairs:
            return blocked("no_liquid_synchronized_pair")
        # Same delivery month first; then nearer months, not the loudest Z-score.
        if pair_selector is None:
            a, b = min(pairs, key=lambda p: (p[0].month != p[1].month, max(p[0].month, p[1].month), p[0].month, p[1].month))
        else:
            selected = pair_selector(pairs)
            if selected is None:
                return blocked("replay_entry_filter")
            a, b = selected
        c = mtwn_by_month[b.month]
        result["pair"] = [a.code, b.code]
        try:
            stats = baseline(baseline_stats, now)
        except (TypeError, ValueError, KeyError):
            return blocked("exact_pair_baseline_unavailable")

    try:
        mean, std = float(stats["mean"]), float(stats["std"])
        if not stats.get("asof") or not isfinite(mean) or not isfinite(std) or std <= 0:
            return blocked("invalid_held_baseline")
    except (AttributeError, KeyError, TypeError, ValueError):
        return blocked("invalid_held_baseline")
    x, y, z = books[a.code], books[b.code], books[c.code]
    sides = {"buy": (x.ask, y.bid, z.bid, x.ask_size, y.bid_size, z.bid_size),
             "sell": (x.bid, y.ask, z.ask, x.bid_size, y.ask_size, z.ask_size)}
    result.update(baseline_asof=stats["asof"], quote_times=[x.ts.isoformat(), y.ts.isoformat()],
                  status="ready", reason=None)
    for side, (txf, twn, mtwn, txf_qty, twn_qty, mtwn_qty) in sides.items():
        sp, z = compute_spread(txf, twn, fx, mean, std)
        result["sides"][side] = dict(txf=txf, twn=twn, mtwn=mtwn, spread=sp, z=z,
                                     txf_size=txf_qty, twn_size=twn_qty, mtwn_size=mtwn_qty)
    if held:
        side = "sell" if state == "long" else "buy"
    elif result["sides"]["buy"]["z"] < -entry_z:
        side = "buy"
    elif result["sides"]["sell"]["z"] > entry_z:
        side = "sell"
    else:
        return result, None
    prices = result["sides"][side]
    decision = decide_signal(state, prices["z"], prices["spread"], entry_z=entry.get("z"),
                             entry_spread=entry.get("spread"), entry_z_thresh=entry_z,
                             exit_reversion=exit_reversion, stop_pct=stop_pct)
    if held and force_exit and not decision.signal:
        decision = Decision("flat", "平倉訊號（預留平倉時間）", "time_exit")
    if not decision.signal:
        return result, None
    result["action"] = side
    # 分批平倉（2026-12-24）：本輪可平量 = min(盤面深度, 剩餘部位)；
    # 停損輪次至少出 1（能出多少先出多少）；三腿全 0 才算深度不足。
    remaining = pos.get("remaining") or dict(QTY)
    exec_qty = {
        "txf": min(int(prices["txf_size"]), int(remaining.get("txf", QTY["TXF"]))),
        "twn": min(int(prices["twn_size"]), int(remaining.get("twn", QTY["TWN"]))),
        "mtwn": min(int(prices["mtwn_size"]), int(remaining.get("mtwn", QTY["MTWN"]))),
    }
    if decision.reason == "stop":
        for leg, size, default in (("txf", prices["txf_size"], QTY["TXF"]),
                                   ("twn", prices["twn_size"], QTY["TWN"]),
                                   ("mtwn", prices["mtwn_size"], QTY["MTWN"])):
            if int(remaining.get(leg, default)) > 0 and int(size) >= 1:
                exec_qty[leg] = max(exec_qty[leg], 1)
    if all(v <= 0 for v in exec_qty.values()):
        return blocked("held_exit_depth_insufficient")
    return result, (decision, {**prices, "exec_qty": exec_qty, "remaining": remaining,
                               "reason": decision.reason, "policy": POLICY,
                               "txf_code": a.code, "twn_code": b.code, "mtwn_code": c.code, "baseline": stats})
