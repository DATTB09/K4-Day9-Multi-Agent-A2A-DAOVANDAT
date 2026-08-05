"""Payment-domain deterministic fact collector; it never decides policy outcomes."""

from __future__ import annotations

from src.agents.base import BaseAgent
from src.data.repository import calculate_expected_total, calculate_freight_total, calculate_item_total, calculate_payment_difference, calculate_payment_total, is_payment_reconciled
from src.domain.handoff import Fact, Handoff


class PaymentAgent(BaseAgent):
    name = "payment_agent"
    question = "Reconcile payment rows against claimed-order item and freight totals."

    def run(self, case_id: str, order_id: str) -> Handoff:
        if self.repository.get_order(order_id) is None: return self.missing_order_handoff(case_id, order_id)
        items, payments = self.repository.get_order_items(order_id), self.repository.get_order_payments(order_id)
        evidence = [f"payment:{order_id}:{payment['payment_sequential']}" for payment in payments]
        evidence.extend(f"item:{order_id}:{item['order_item_id']}" for item in items)
        missing: list[str] = []
        if not payments: missing.append("order_payments (no payment rows)")
        if not items: missing.extend(["order_items (no item rows)", "expected_total_brl", "difference_brl", "reconciled"])
        payment_ids = [f"{order_id}:{payment['payment_sequential']}" for payment in payments]
        payment_types = [payment["payment_type"] for payment in payments]
        return Handoff(
            case_id, self.name, "coordinator_agent", self.question,
            facts=[
                Fact("payment_count", len(payments), evidence), Fact("payment_ids", payment_ids, evidence), Fact("payment_types", payment_types, evidence),
                Fact("item_total_brl", calculate_item_total(items), evidence), Fact("freight_total_brl", calculate_freight_total(items), evidence),
                Fact("expected_total_brl", calculate_expected_total(items), evidence), Fact("payment_total_brl", calculate_payment_total(payments), evidence),
                Fact("difference_brl", calculate_payment_difference(items, payments), evidence), Fact("reconciled", is_payment_reconciled(items, payments), evidence),
                Fact("split_payment", len(payments) >= 2, evidence),
            ], missing_facts=missing, recommended_next_step="Send payment facts to coordinator agent; do not infer a primary issue.", claimed_order_id=order_id,
        )
