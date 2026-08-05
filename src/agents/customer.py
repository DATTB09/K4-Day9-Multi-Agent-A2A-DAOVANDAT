"""Customer-domain fact collector using orders and customers only."""

from __future__ import annotations

from src.agents.base import BaseAgent
from src.domain.handoff import Fact, Handoff


class CustomerAgent(BaseAgent):
    name = "customer_agent"
    question = "Find the claimed order's customer identity and related order history."

    def run(self, case_id: str, order_id: str) -> Handoff:
        order = self.repository.get_order(order_id)
        if order is None: return self.missing_order_handoff(case_id, order_id)
        evidence = [f"order:{order_id}"]
        customer = self.repository.get_customer_by_customer_id(order["customer_id"])
        if customer is None:
            return Handoff(case_id, self.name, "coordinator_agent", self.question, missing_facts=[f"customer_id:{order['customer_id']} (not found)"], recommended_next_step="Verify the customer reference before continuing.", claimed_order_id=order_id)
        unique_id = customer["customer_unique_id"]
        related = self.repository.get_related_orders(unique_id, exclude_order_id=order_id) if unique_id else []
        missing = [] if unique_id else ["customer_unique_id"]
        return Handoff(
            case_id, self.name, "coordinator_agent", self.question,
            facts=[
                Fact("customer_id", order["customer_id"], evidence), Fact("customer_unique_id", unique_id, evidence),
                Fact("related_order_ids", related, evidence), Fact("related_order_count", len(related), evidence),
                Fact("repeat_customer", bool(related), evidence),
            ], missing_facts=missing, recommended_next_step="Send customer context to coordinator agent.", claimed_order_id=order_id,
        )
