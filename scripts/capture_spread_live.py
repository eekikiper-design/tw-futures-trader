"""Bounded read-only live capture of TXF / TWN / MTWN depth (short window).

Wires the two adapters in ``tw_futures.monitor.live_capture`` to the real
vendors for a bounded window, archives to ``tw_futures_readonly_raw/v1``, and
shuts down cleanly.  Read-only: no orders, no monitor state mutation.

Run from the repo root::

    .venv\\Scripts\\python.exe scripts\\capture_spread_live.py \\
        --duration 600 --out data/sgx/capture

Prereqs (see READONLY_CAPTURE_CHECKLIST_2026-12-21.md section 2): Shioaji
key in the environment (SJ_API_KEY / SJ_SEC_KEY), MDC config.json
(host/user/pwd) in spf-twn/, and the two vendor clock/contract checks done.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))
sys.path.insert(0, str(REPO.parent / "spf-twn"))

from tw_futures.monitor.live_capture import (  # noqa: E402
    attach_shioaji_txf,
    mdc_quotation_dict,
    now_aware,
)
from tw_futures.monitor.readonly_capture import CaptureSession, TAIPEI  # noqa: E402
from tw_futures.monitor.shioaji_quote import monthly_txf  # noqa: E402
from twn_quote import SpfMdcClient, find_exchange  # noqa: E402


class _RawMdcClient(SpfMdcClient):
    """SpfMdcClient whose quotation_change archives the RAW MdcsQuotation.

    The base class wraps each quote in ``PyMdcQuote.MdcQuotation`` (dropping
    Depth.Date/Time).  Binding here (before ``mdca_connection_create``) lets us
    read the raw struct, so the unverified MDC clock is preserved verbatim.
    """

    def __init__(self, session: CaptureSession) -> None:
        self._session = session
        super().__init__()

    def _on_quotation_change(self, handle, quotation, state) -> None:
        if state & 0x3:
            try:
                self._session.mdc_quote(mdc_quotation_dict(quotation[0]),
                                        now_aware(), source_ts=None)
            except Exception as exc:  # noqa: BLE001
                print(f"[capture] mdc: {type(exc).__name__}: {exc}", file=sys.stderr)


def _ym_from_delivery(delivery_ym: int) -> str | None:
    if not delivery_ym:
        return None
    if delivery_ym < 10000:            # YYMM
        y, m = 2000 + delivery_ym // 100, delivery_ym % 100
    else:                              # YYYYMM
        y, m = delivery_ym // 100, delivery_ym % 100
    return f"{y:04d}{m:02d}" if 1 <= m <= 12 else None


def _mdc_code(root: str, code: str) -> str:
    if code.startswith(f"{root}."):
        return code
    return f"{root}.{code}" if "." not in code else code


def _mdc_instruments(client: SpfMdcClient, root: str) -> list[dict]:
    rows = []
    for c in client.commodities:
        if c.get("exchange") != "SMX" or c.get("root") != root:
            continue
        code = c["code"]
        if "/" in code:                # calendar spread (e.g. TWN.2612/2701) is never a leg
            continue
        month = _ym_from_delivery(c["delivery_ym"])
        if not month:
            continue
        sd = c.get("settlement_date")
        if sd and sd > 0:
            text = f"{sd:08d}"
            try:
                expiry = datetime(int(text[:4]), int(text[4:6]), int(text[6:8]), tzinfo=TAIPEI)
            except ValueError:
                continue
        else:
            # MDC returns settlement_date=0; placeholder = last day of the contract
            # month (NOT the official expiry -- still pending official calendar).
            y, m = int(month[:4]), int(month[4:6])
            import calendar
            expiry = datetime(y, m, calendar.monthrange(y, m)[1], tzinfo=TAIPEI)
        rows.append({"root": root, "code": _mdc_code(root, code),
                     "exchange": "SMX", "month": month,
                     "expiry": expiry.isoformat()})
    return rows


def _redirect_shioaji_env() -> None:
    """Point HOME/TMP/APPDATA at a writable dir so the Shioaji SDK can create
    its token pool (mirrors scripts/run_monitor_autostart.cmd)."""
    ws = REPO.parent / ".shioaji_env"
    for sub in ("home", "tmp", "localappdata", "appdata"):
        (ws / sub).mkdir(parents=True, exist_ok=True)
    os.environ["HOME"] = str(ws / "home")
    os.environ["USERPROFILE"] = str(ws / "home")
    os.environ["TMP"] = str(ws / "tmp")
    os.environ["TEMP"] = str(ws / "tmp")
    os.environ["LOCALAPPDATA"] = str(ws / "localappdata")
    os.environ["APPDATA"] = str(ws / "appdata")


def _shioaji_instruments(contracts) -> list[dict]:
    rows = []
    for contract, _orig in monthly_txf(contracts).values():
        rows.append({"root": "TXF", "code": contract.code, "exchange": "TAIFEX",
                     "month": contract.month, "expiry": contract.expiry.isoformat()})
    return rows


def _placeholder_smx(txf_rows: list[dict]) -> list[dict]:
    """Mirror TXF near/next months as placeholder TWN/MTWN rows so a
    Shioaji-only (--no-mdc) run can still pass the three-root selection.  These
    are never subscribed and no MDC quote is archived for them."""
    out = []
    for r in txf_rows:
        for root in ("TWN", "MTWN"):
            out.append({"root": root, "code": f"{root}.{r['month'][2:]}",
                        "exchange": "SMX", "month": r["month"], "expiry": r["expiry"]})
    return out


def _close_mdc_guarded(mdck, timeout: float = 5.0) -> None:
    """Close the MDC connection with a timeout guard: ``mdca_connection_close``
    can block indefinitely, so run it on a daemon thread and abandon on timeout.
    The process exit releases the DLL regardless."""
    import threading
    done = threading.Event()

    def _do_close() -> None:
        try:
            mdck.close()
        finally:
            done.set()

    threading.Thread(target=_do_close, daemon=True).start()
    if not done.wait(timeout):
        print(f"[capture] MDC close 逾時 {timeout}s，放棄（程序結束會釋放）", file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--duration", type=float, default=600.0, help="短窗秒數")
    ap.add_argument("--out", default=str(REPO / "data/sgx/capture"))
    ap.add_argument("--mdc-config", default=str(REPO.parent / "spf-twn/config.json"))
    ap.add_argument("--no-shioaji", action="store_true")
    ap.add_argument("--no-mdc", action="store_true")
    ap.add_argument("--observe-every", type=float, default=5.0)
    args = ap.parse_args(argv)

    out = Path(args.out)
    if not out.is_absolute():
        # twn_quote.py does os.chdir(spf-twn) at import, so anchor to REPO.
        out = REPO / out
    out.mkdir(parents=True, exist_ok=True)
    recorded_at = datetime.now(TAIPEI)
    archive = out / f"raw-{recorded_at:%Y%m%d-%H%M%S}.jsonl"
    session = CaptureSession(archive, recorded_at=recorded_at, synthetic=False,
                             note="short-window read-only live capture")

    api = None
    mdck = None
    selected = {}
    try:
        # --- catalog both feeds first -------------------------------------
        if not args.no_shioaji:
            _redirect_shioaji_env()
            import shioaji as sj
            api = sj.Shioaji()
            api.login(api_key=os.environ["SJ_API_KEY"].strip(),
                      secret_key=os.environ["SJ_SEC_KEY"].strip())
            session.feed("shioaji", "connected", now_aware())
            txf_rows = _shioaji_instruments(api.contracts.futures("TXF"))
            session.catalog("shioaji", txf_rows, now_aware())
            if args.no_mdc:
                session.catalog("spf_mdc", _placeholder_smx(txf_rows), now_aware())

        if not args.no_mdc:
            mdck = _RawMdcClient(session)
            cred = json.loads(Path(args.mdc_config).read_text(encoding="utf-8"))
            if not mdck.connect(cred["host"], cred["user"], cred["pwd"]):
                print("MDC 登入失敗", file=sys.stderr)
                return 2
            mdck.commodity_request()
            if not mdck.wait_commodities():
                print("MDC 商品查詢逾時", file=sys.stderr)
                return 2
            session.feed("spf_mdc", "connected", now_aware())
            session.catalog("spf_mdc", _mdc_instruments(mdck, "TWN")
                            + _mdc_instruments(mdck, "MTWN"), now_aware())

        # --- select the six near/next contracts ---------------------------
        selected = session.select(now_aware())

        # --- subscribe the selected contracts, then attach callbacks -------
        if api is not None:
            import shioaji as sj
            txf = [c for c in api.contracts.futures("TXF") if c.code in
                   {inst.code for inst in selected["TXF"]}]
            for contract in txf:
                api.subscribe(contract, quote_type=sj.QuoteType.BidAsk,
                              version=sj.QuoteVersion.v1)
            attach_shioaji_txf(session, api)

        if mdck is not None:
            exchange = find_exchange(mdck, "SMX")
            codes = [inst.code for inst in selected["TWN"] + selected["MTWN"]]
            mdck.subscribe(exchange, codes)

        # --- bounded run --------------------------------------------------
        end = time.monotonic() + args.duration
        while time.monotonic() < end:
            session.observe(now_aware())
            time.sleep(args.observe_every)
    finally:
        session.close()
        if mdck is not None:
            _close_mdc_guarded(mdck)
        if api is not None:
            try:
                api.logout()
            except Exception:
                pass

    print(f"archive: {archive}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
