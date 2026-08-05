"""Delivery-domain fact collector without responsibility or policy decisions."""

from __future__ import annotations

from datetime import datetime

from src.agents.base import BaseAgent
from src.data.normalizers import json_safe
from src.data.repository import calculate_delivery_variance_hours, calculate_handoff_variance_hours
from src.domain.handoff import Fact, Handoff


class DeliveryAgent(BaseAgent):
    name = "delivery_agent"
    question = "Collect delivery timestamps and seller handoff timing for the claimed order."

    def run(self, case_id: str, order_id: str) -> Handoff:
        order = self.repository.get_order(order_id)
        if order is None: return self.missing_order_handoff(case_id, order_id)
        items = self.repository.get_order_items(order_id)
        evidence = [f"order:{order_id}"]
        missing: list[str] = []
        for field in ("order_delivered_customer_date", "order_estimated_delivery_date", "order_delivered_carrier_date"):
            if order[field] is None: missing.append(field)
        if not items: missing.append("order_items (no item rows)")
        by_seller: dict[str, dict] = {}
        for item in items:
            evidence.append(f"item:{order_id}:{item['order_item_id']}")
            if item["seller_id"] not in by_seller:
                by_seller[item["seller_id"]] = item
            else:
                old = by_seller[item["seller_id"]]["shipping_limit_date"]
                new = item["shipping_limit_date"]
                if old is None or (new is not None and new < old): by_seller[item["seller_id"]] = item
        analyses, late_ids = [], []
        for seller_id, item in by_seller.items():
            evidence.append(f"seller:{seller_id}")
            if item["shipping_limit_date"] is None: missing.append(f"shipping_limit_date for item:{order_id}:{item['order_item_id']}")
            variance = calculate_handoff_variance_hours(order, item)
            late = None if variance is None else variance > 0
            analysis = {"seller_id": seller_id, "shipping_limit_at": item["shipping_limit_date"], "handoff_variance_hours": variance, "late_handoff": late}
            analyses.append(json_safe(analysis))
            if late is True: late_ids.append(seller_id)
        delivery_variance = calculate_delivery_variance_hours(order)
        delivery_late = None if delivery_variance is None else delivery_variance > 0
        return Handoff(
            case_id, self.name, "coordinator_agent", self.question,
            facts=[
                Fact("delivered_at", order["order_delivered_customer_date"], evidence), Fact("estimated_delivery_at", order["order_estimated_delivery_date"], evidence),
                Fact("carrier_handoff_at", order["order_delivered_carrier_date"], evidence), Fact("delivery_variance_hours", delivery_variance, evidence),
                Fact("delivery_late", delivery_late, evidence), Fact("seller_handoff_analysis", analyses, evidence),
                Fact("late_handoff_seller_ids", late_ids, evidence), Fact("seller_handoff_late", None if not analyses or any(row["late_handoff"] is None for row in analyses) and not late_ids else bool(late_ids), evidence),
            ], missing_facts=missing, recommended_next_step="Send delivery facts to coordinator agent; do not assign responsibility yet.", claimed_order_id=order_id,
        )
