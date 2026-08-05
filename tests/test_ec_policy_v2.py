import json
import unittest

from src.agents.policy import PolicyAgent
from src.domain.handoff import Fact, Handoff
from src.policy.ec_policy_v2 import RULES


CASE_ID, ORDER_ID = "EC_TEST", "order-1"


def handoffs(**overrides):
    values = {
        "order_status": "delivered", "payment_total_brl": 100.0, "freight_total_brl": 12.345,
        "payment_count": 1, "reconciled": True, "delivery_late": False,
        "late_handoff_seller_ids": [], "seller_handoff_late": False,
        "multi_item_order": False, "multi_seller_order": False, "split_payment": False,
        "repeat_customer": False, "multiple_categories": False,
    }
    values.update(overrides)
    order_evidence = [f"order:{ORDER_ID}"]
    customer = Handoff(CASE_ID, "customer_agent", "coordinator_agent", "customer", [Fact("repeat_customer", values["repeat_customer"], order_evidence)], claimed_order_id=ORDER_ID)
    product = Handoff(CASE_ID, "order_product_agent", "coordinator_agent", "product", [
        Fact("order_status", values["order_status"], order_evidence), Fact("multi_item_order", values["multi_item_order"], order_evidence),
        Fact("multi_seller_order", values["multi_seller_order"], order_evidence), Fact("multiple_categories", values["multiple_categories"], order_evidence),
    ], claimed_order_id=ORDER_ID)
    payment = Handoff(CASE_ID, "payment_agent", "coordinator_agent", "payment", [
        Fact("payment_total_brl", values["payment_total_brl"], order_evidence), Fact("freight_total_brl", values["freight_total_brl"], order_evidence),
        Fact("payment_count", values["payment_count"], order_evidence), Fact("reconciled", values["reconciled"], order_evidence), Fact("split_payment", values["split_payment"], order_evidence),
    ], claimed_order_id=ORDER_ID)
    late_ids = values["late_handoff_seller_ids"]
    seller_evidence = order_evidence + [f"seller:{seller_id}" for seller_id in late_ids]
    delivery = Handoff(CASE_ID, "delivery_agent", "coordinator_agent", "delivery", [
        Fact("delivery_late", values["delivery_late"], order_evidence), Fact("late_handoff_seller_ids", late_ids, seller_evidence),
        Fact("seller_handoff_late", values["seller_handoff_late"], seller_evidence),
    ], missing_facts=values.get("missing_facts", []), claimed_order_id=ORDER_ID)
    return [customer, product, payment, delivery]


def decide(**kwargs):
    return PolicyAgent().run(CASE_ID, ORDER_ID, handoffs(**kwargs))


class EcPolicyV2Tests(unittest.TestCase):
    def test_canceled_and_unavailable_paid_have_priority(self):
        canceled = decide(order_status="canceled", payment_count=2, split_payment=True)
        unavailable = decide(order_status="unavailable", delivery_late=True, late_handoff_seller_ids=["seller-1"], seller_handoff_late=True)
        self.assertEqual("canceled_order_paid", canceled.primary_issue)
        self.assertEqual(100.0, canceled.recommended_refund_brl)
        self.assertEqual("unavailable_order_paid", unavailable.primary_issue)
        self.assertEqual("OLIST_PLATFORM", unavailable.responsible_parties[0]["party_id"])

    def test_seller_and_logistics_late_delivery(self):
        seller = decide(delivery_late=True, late_handoff_seller_ids=["seller-2"], seller_handoff_late=True)
        logistics = decide(delivery_late=True, late_handoff_seller_ids=[], seller_handoff_late=False)
        self.assertEqual("late_delivery_seller", seller.primary_issue)
        self.assertEqual([{"party_type": "seller", "party_id": "seller-2"}], seller.responsible_parties)
        self.assertEqual("late_delivery_logistics", logistics.primary_issue)
        self.assertEqual("LOGISTICS_PROVIDER", logistics.responsible_parties[0]["party_id"])

    def test_only_late_sellers_are_responsible_and_evidence_is_policy_evidence(self):
        result = decide(delivery_late=True, late_handoff_seller_ids=["seller-2", "seller-2"], seller_handoff_late=True, multi_seller_order=True)
        self.assertEqual(["seller-2"], [party["party_id"] for party in result.responsible_parties])
        self.assertEqual(["policy:SELLER_HANDOFF_AFTER_LIMIT"], result.policy_evidence_ids)
        self.assertIn("seller:seller-2", result.source_evidence_ids)

    def test_rules_are_declarative_and_priority_is_fixed(self):
        self.assertEqual([1, 2, 3, 4, 5, 6], [rule.priority for rule in RULES])
        for rule in RULES:
            self.assertTrue(rule.name)
            self.assertTrue(rule.required_facts)
            self.assertTrue(callable(rule.predicate))
            self.assertTrue(callable(rule.decision_builder))

    def test_valid_split_and_unsupported_late_claim(self):
        split = decide(payment_count=2, split_payment=True, reconciled=True, delivery_late=False)
        unsupported = decide(payment_count=1, reconciled=True, delivery_late=False)
        self.assertEqual("valid_split_payment", split.primary_issue)
        self.assertNotIn("verify_payment_allocation", split.resolution_actions)
        self.assertEqual("unsupported_late_claim", unsupported.primary_issue)

    def test_missing_handoff_timestamp_payment_and_freight_fail_closed(self):
        timestamp = decide(delivery_late=True, seller_handoff_late=None, late_handoff_seller_ids=[])
        payment = decide(order_status="canceled", payment_total_brl=None)
        freight = decide(delivery_late=True, seller_handoff_late=False, late_handoff_seller_ids=[], freight_total_brl=None)
        self.assertEqual("insufficient_facts", timestamp.decision_status)
        self.assertEqual("insufficient_facts", payment.decision_status)
        self.assertEqual("insufficient_facts", freight.decision_status)

    def test_secondary_actions_refund_rounding_and_no_duplicates(self):
        result = decide(delivery_late=True, seller_handoff_late=True, late_handoff_seller_ids=["seller-1"], payment_count=2, split_payment=True, multi_item_order=True, multi_seller_order=True, repeat_customer=True, multiple_categories=True)
        self.assertEqual(["multi_item_order", "multi_seller_order", "split_payment", "repeat_customer", "multiple_categories"], result.secondary_issues)
        self.assertEqual(12.35, result.recommended_refund_brl)
        self.assertEqual(["refund_freight"], result.resolution_actions)
        self.assertEqual(len(result.resolution_actions), len(set(result.resolution_actions)))

    def test_json_safety_and_deterministic_confidence(self):
        first = decide(payment_count=2, split_payment=True)
        second = decide(payment_count=2, split_payment=True)
        json.dumps(first.to_dict(), allow_nan=False)
        self.assertEqual(first.confidence, second.confidence)
        self.assertGreaterEqual(first.confidence, 0); self.assertLessEqual(first.confidence, 1)

    def test_missing_agent_handoff_is_insufficient(self):
        result = PolicyAgent().run(CASE_ID, ORDER_ID, handoffs()[:-1])
        self.assertEqual("insufficient_facts", result.decision_status)
        self.assertIn("handoff:delivery_agent", result.missing_facts)


if __name__ == "__main__":
    unittest.main()
