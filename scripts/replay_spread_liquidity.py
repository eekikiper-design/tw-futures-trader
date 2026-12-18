"""Compare the 10- and 7-full-session liquidity policies using local captures only."""
import argparse
from datetime import date
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from tw_futures.monitor.executable import aware
from tw_futures.monitor.liquidity_replay import Calendar, Window, decode_frame, replay


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("frames", type=Path, help="chronological L1 frames (JSONL), not OHLCV")
    parser.add_argument("calendar", type=Path, help="verified two-market overlap schedule (JSON)")
    parser.add_argument("--max-hold-days", type=int, default=5)
    parser.add_argument("--exit-days", type=int, default=2)
    parser.add_argument("--cross-month", action="store_true", help="run a separate cross-month experiment")
    args = parser.parse_args()
    try:
        payload = json.loads(args.calendar.read_text(encoding="utf-8"))
        calendar = Calendar(date.fromisoformat(payload["through"]), tuple(
            Window(date.fromisoformat(row["trading_day"]), aware(row["start"]), aware(row["end"]))
            for row in payload["windows"]
        ))
        results = []
        for floor in (10, 7):
            with args.frames.open(encoding="utf-8") as f:
                result = replay((decode_frame(json.loads(line)) for line in f if line.strip()), calendar,
                                min_days=floor, exit_days=args.exit_days, hold_days=args.max_hold_days,
                                allow_cross_month=args.cross_month)
            if not result["counts"].get("joint_session_frames"):
                raise ValueError("no exchange depth samples in jointly open sessions")
            if not all(result["counts"].get(f"{root}_depth_updates") for root in ("TXF", "MTWN")):
                raise ValueError("historical TXF and MTWN exchange depth are both required")
            results.append(result)
        print(json.dumps({"mode": "offline_l1_simulation", "cross_month": args.cross_month, "scenarios": results},
                         indent=2, ensure_ascii=False))
    except (OSError, ValueError, TypeError, AttributeError, KeyError) as exc:
        parser.exit(2, f"cannot run historical replay: {exc}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
