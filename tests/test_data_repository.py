import math
import unittest

from src.data.normalizers import json_safe
from src.data.repository import OlistRepository, calculate_delivery_variance_hours, calculate_expected_total, calculate_freight_total, calculate_handoff_variance_hours, calculate_item_total, calculate_payment_difference, calculate_payment_total, is_payment_reconciled


MULTI_ITEM_PAYMENT_ORDER = "03ecec245220b63fd7f68c1737ba99ba"
REPEAT_CUSTOMER_ORDER = "e481f51cbdc54678b7cc49136f2d6af7"
MISSING_DELIVERY_ORDER = "136cce7faa42fdb2cefd53fdc79a6098"
NO_ITEM_ORDER = "8e24261a7e58791d10cb1bf9da94df5c"


class DataRepositoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.repository = OlistRepository()

    def test_find_existing_and_missing_order(self):
        self.assertIsNotNone(self.repository.get_order(MULTI_ITEM_PAYMENT_ORDER))
        self.assertIsNone(self.repository.get_order("does-not-exist"))

    def test_items_and_payments_are_complete_and_sorted(self):
        items = self.repository.get_order_items(MULTI_ITEM_PAYMENT_ORDER)
        payments = self.repository.get_order_payments(MULTI_ITEM_PAYMENT_ORDER)
        self.assertGreaterEqual(len(items), 2)
        self.assertGreaterEqual(len(payments), 2)
        self.assertEqual(sorted(item["order_item_id"] for item in items), [item["order_item_id"] for item in items])
        self.assertEqual(sorted(payment["payment_sequential"] for payment in payments), [payment["payment_sequential"] for payment in payments])

    def test_customer_history_uses_unique_id_and_excludes_claimed_order(self):
        context = self.repository.get_customer_context_for_order(REPEAT_CUSTOMER_ORDER)
        self.assertIsNotNone(context["customer_unique_id"])
        self.assertNotIn(REPEAT_CUSTOMER_ORDER, context["related_order_ids"])
        self.assertGreaterEqual(len(context["related_order_ids"]), 1)

    def test_financial_calculations_and_installments(self):
        items = self.repository.get_order_items(MULTI_ITEM_PAYMENT_ORDER)
        payments = self.repository.get_order_payments(MULTI_ITEM_PAYMENT_ORDER)
        self.assertAlmostEqual(calculate_item_total(items) + calculate_freight_total(items), calculate_expected_total(items), places=2)
        self.assertAlmostEqual(calculate_payment_total(payments) - calculate_expected_total(items), calculate_payment_difference(items, payments), places=2)
        raw_payment_sum = round(sum(float(payment["payment_value"]) for payment in payments), 2)
        self.assertEqual(raw_payment_sum, calculate_payment_total(payments))
        self.assertIsInstance(is_payment_reconciled(items, payments), bool)

    def test_timestamp_calculations_and_missing_timestamps(self):
        order = self.repository.get_order(MULTI_ITEM_PAYMENT_ORDER)
        item = self.repository.get_order_items(MULTI_ITEM_PAYMENT_ORDER)[0]
        self.assertIsInstance(calculate_delivery_variance_hours(order), float)
        self.assertIsInstance(calculate_handoff_variance_hours(order, item), float)
        self.assertIsNone(calculate_delivery_variance_hours(self.repository.get_order(MISSING_DELIVERY_ORDER)))

    def test_order_without_items_has_null_item_dependent_facts(self):
        context = self.repository.get_complete_order_context(NO_ITEM_ORDER)
        self.assertEqual([], context["items"])
        self.assertEqual([], context["sellers"])
        self.assertEqual([], context["products"])
        self.assertEqual([], context["categories"])
        self.assertIsNone(calculate_expected_total(context["items"]))
        self.assertIsNone(calculate_payment_difference(context["items"], context["payments"]))
        self.assertIsNone(is_payment_reconciled(context["items"], context["payments"]))

    def test_complete_context_is_json_safe_and_has_no_nan(self):
        context = json_safe(self.repository.get_complete_order_context(MULTI_ITEM_PAYMENT_ORDER))
        def visit(value):
            if isinstance(value, float): self.assertFalse(math.isnan(value))
            elif isinstance(value, list):
                for item in value: visit(item)
            elif isinstance(value, dict):
                for item in value.values(): visit(item)
        visit(context)


if __name__ == "__main__":
    unittest.main()
