import json
import math
import unittest

from src.agents import CustomerAgent, DeliveryAgent, OrderProductAgent, PaymentAgent
from src.data.repository import OlistRepository


def facts(handoff):
    return {fact["field"]: fact["value"] for fact in handoff.to_dict()["facts"]}


class DomainAgentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.repository = OlistRepository()

    def find_order(self, predicate):
        for order_id in self.repository.orders_by_id:
            if predicate(order_id): return order_id
        self.fail("No matching real Olist order found")

    def test_customer_identity_history_and_nonexistent_order(self):
        order_id = self.find_order(lambda oid: len(self.repository.get_customer_context_for_order(oid)["related_order_ids"]) > 0)
        handoff = CustomerAgent(self.repository).run("EC_TEST", order_id)
        data = facts(handoff)
        self.assertEqual(self.repository.get_customer_context_for_order(order_id)["customer_unique_id"], data["customer_unique_id"])
        self.assertNotIn(order_id, data["related_order_ids"])
        self.assertTrue(data["repeat_customer"])
        self.assertTrue(CustomerAgent(self.repository).run("EC_TEST", "missing-order").missing_facts)

    def test_order_product_multi_item_seller_and_category(self):
        order_id = self.find_order(lambda oid: (lambda f: f["multi_item_order"] and f["multi_seller_order"] and f["multiple_categories"])(facts(OrderProductAgent(self.repository).run("EC_TEST", oid))))
        data = facts(OrderProductAgent(self.repository).run("EC_TEST", order_id))
        self.assertGreaterEqual(data["item_count"], 2)
        self.assertGreaterEqual(data["seller_count"], 2)
        self.assertGreaterEqual(data["category_count"], 2)

    def test_payment_facts_and_no_item_order(self):
        order_id = self.find_order(lambda oid: len(self.repository.get_order_payments(oid)) >= 2)
        data = facts(PaymentAgent(self.repository).run("EC_TEST", order_id))
        self.assertTrue(data["split_payment"])
        self.assertEqual([row["payment_type"] for row in self.repository.get_order_payments(order_id)], data["payment_types"])
        no_item = self.find_order(lambda oid: not self.repository.get_order_items(oid))
        empty = facts(PaymentAgent(self.repository).run("EC_TEST", no_item))
        self.assertIsNone(empty["expected_total_brl"]); self.assertIsNone(empty["difference_brl"]); self.assertIsNone(empty["reconciled"])

    def test_delivery_missing_late_and_seller_handoff_late(self):
        missing = self.find_order(lambda oid: self.repository.get_order(oid)["order_delivered_customer_date"] is None)
        self.assertIsNone(facts(DeliveryAgent(self.repository).run("EC_TEST", missing))["delivery_variance_hours"])
        late = self.find_order(lambda oid: facts(DeliveryAgent(self.repository).run("EC_TEST", oid))["delivery_late"] is True)
        late_facts = facts(DeliveryAgent(self.repository).run("EC_TEST", late))
        self.assertTrue(late_facts["delivery_late"])
        handoff_late = self.find_order(lambda oid: bool(facts(DeliveryAgent(self.repository).run("EC_TEST", oid))["late_handoff_seller_ids"]))
        self.assertTrue(facts(DeliveryAgent(self.repository).run("EC_TEST", handoff_late))["late_handoff_seller_ids"])

    def test_evidence_and_handoff_are_json_safe(self):
        order_id = next(iter(self.repository.orders_by_id))
        items = self.repository.get_order_items(order_id)
        payments = self.repository.get_order_payments(order_id)
        valid_evidence = {f"order:{order_id}"}
        valid_evidence.update(f"item:{order_id}:{item['order_item_id']}" for item in items)
        valid_evidence.update(f"payment:{order_id}:{payment['payment_sequential']}" for payment in payments)
        valid_evidence.update(f"seller:{item['seller_id']}" for item in items if self.repository.get_seller(item["seller_id"]) is not None)
        handoffs = [agent.run("EC_TEST", order_id).to_dict() for agent in [CustomerAgent(self.repository), OrderProductAgent(self.repository), PaymentAgent(self.repository), DeliveryAgent(self.repository)]]
        json.dumps(handoffs, allow_nan=False)
        for handoff in handoffs:
            for fact in handoff["facts"]:
                for evidence in fact["evidence_ids"]:
                    self.assertRegex(evidence, r"^(order:[^:]+|item:[^:]+:[^:]+|payment:[^:]+:[^:]+|seller:[^:]+)$")
                    self.assertIn(evidence, valid_evidence)
        def visit(value):
            if isinstance(value, float): self.assertFalse(math.isnan(value))
            elif isinstance(value, list):
                for entry in value: visit(entry)
            elif isinstance(value, dict):
                for entry in value.values(): visit(entry)
        visit(handoffs)


if __name__ == "__main__":
    unittest.main()
