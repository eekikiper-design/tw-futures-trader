from datetime import datetime, timezone
from types import SimpleNamespace

from tw_futures.broker.ledger import apply_fill
from tw_futures.engine.kernel import ExecutionKernel
from tw_futures.models import Fill, Side


def test_two_close_fills_record_only_executed_quantity_and_allocate_entry_cost_once():
    ts = datetime(2026, 12, 18, 12, tzinfo=timezone.utc)
    spec = SimpleNamespace(underlying="TXF", multiplier=200, margin_rate=.1)

    class PartialBroker:
        positions = {}

        def place_market_order(self, spec, side, qty, ref_price, ts, reason, reduce_only=False):
            fill = Fill(spec.underlying, side, 1, ref_price, ts, fee=3)
            apply_fill(self.positions, spec, fill)
            return fill

    broker = PartialBroker()
    apply_fill(broker.positions, spec, Fill("TXF", Side.BUY, 2, 100, ts, fee=8, tax=2))
    kernel = ExecutionKernel(None, None, broker)
    pos = broker.positions["TXF"]

    first = kernel.close_position(spec, pos, 101, ts, "test")
    assert first.qty == 1 and first.fees == 8
    assert pos.qty == 1 and pos.entry_fees == 4 and pos.entry_tax == 1
    second = kernel.close_position(spec, pos, 102, ts, "test")
    assert second.qty == 1 and second.fees == 8
    assert pos.qty == 0
