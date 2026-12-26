from datetime import UTC, datetime, timedelta
from unittest import TestCase

from app.models import Order, OrderStatusEvent
from app.simulator import advance_order


class SimulatorTests(TestCase):
    def setUp(self):
        self.start = datetime(2026, 1, 1, tzinfo=UTC)
        self.order = Order(
            status="PLACED", placed_at=self.start, updated_at=self.start,
            events=[OrderStatusEvent(sequence=1, status="PLACED", occurred_at=self.start)],
        )

    def test_exact_boundaries(self):
        for seconds, expected in (
            (14, "PLACED"), (15, "ACCEPTED"), (44, "ACCEPTED"), (45, "PREPARING"),
            (74, "PREPARING"), (75, "OUT_FOR_DELIVERY"), (104, "OUT_FOR_DELIVERY"),
            (105, "DELIVERED"),
        ):
            advance_order(self.order, self.start + timedelta(seconds=seconds))
            self.assertEqual(self.order.status, expected)
        self.assertEqual([event.sequence for event in self.order.events], [1, 2, 3, 4, 5])

    def test_restart_catches_up_without_duplicates(self):
        for _ in range(2):
            advance_order(self.order, self.start + timedelta(hours=1))
        self.assertEqual(self.order.status, "DELIVERED")
        self.assertEqual(
            [e.occurred_at for e in self.order.events],
            [self.start + timedelta(seconds=s) for s in (0, 15, 45, 75, 105)],
        )

    def test_cancel_is_terminal(self):
        self.order.transition_to("CANCELLED", self.start)
        advance_order(self.order, self.start + timedelta(minutes=5))
        self.assertEqual([e.status for e in self.order.events], ["PLACED", "CANCELLED"])

    def test_no_skips_or_time_travel(self):
        with self.assertRaises(ValueError):
            self.order.transition_to("DELIVERED", self.start)
        with self.assertRaises(ValueError):
            self.order.transition_to("ACCEPTED", self.start - timedelta(seconds=1))
