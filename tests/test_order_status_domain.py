import unittest

from app.domain.order_status import CANCELLED, COMPLETED, IN_PROGRESS, NEW, is_order_status


class OrderStatusTests(unittest.TestCase):
    def test_known_statuses(self):
        for status in (NEW, IN_PROGRESS, COMPLETED, CANCELLED):
            with self.subTest(status=status):
                self.assertTrue(is_order_status(status))

    def test_unknown_values(self):
        for status in ("", "unknown", None, [], 1):
            with self.subTest(status=status):
                self.assertFalse(is_order_status(status))
