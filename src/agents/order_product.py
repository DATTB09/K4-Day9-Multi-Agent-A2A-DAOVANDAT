"""Order/product-domain deterministic fact collector."""

from __future__ import annotations

from src.agents.base import BaseAgent
from src.data.normalizers import json_safe
from src.domain.handoff import Fact, Handoff


def unique_in_order(values: list[str | None]) -> list[str]:
    result: list[str] = []
    seen: dict[str, None] = {}
    for value in values:
        if value is not None and value not in seen:
            seen[value] = None
            result.append(value)
    return result


class OrderProductAgent(BaseAgent):
    name = "order_product_agent"
    question = "Collect claimed-order items, sellers, products, categories, and shipping limits."

    def run(self, case_id: str, order_id: str) -> Handoff:
        order = self.repository.get_order(order_id)
        if order is None: return self.missing_order_handoff(case_id, order_id)
        items = self.repository.get_order_items(order_id)
        evidence = [f"order:{order_id}"]
        missing: list[str] = []
        conflicts: list[str] = []
        if not items: missing.append("order_items (no item rows)")
        item_ids, seller_ids, product_ids, categories, item_details = [], [], [], [], []
        for item in items:
            item_id = f"{order_id}:{item['order_item_id']}"
            item_evidence = f"item:{item_id}"
            evidence.append(item_evidence)
            item_ids.append(item_id)
            seller_ids.append(item["seller_id"])
            product_ids.append(item["product_id"])
            product = self.repository.get_product(item["product_id"])
            seller = self.repository.get_seller(item["seller_id"])
            if product is None: missing.append(f"product_id:{item['product_id']} (referenced by {item_evidence})")
            elif product["product_category_name"] is not None: categories.append(product["product_category_name"])
            if seller is None: missing.append(f"seller_id:{item['seller_id']} (referenced by {item_evidence})")
            else: evidence.append(f"seller:{item['seller_id']}")
            item_details.append({"item_id": item_id, "seller_id": item["seller_id"], "product_id": item["product_id"], "shipping_limit_at": item["shipping_limit_date"]})
        seller_ids, product_ids, categories = unique_in_order(seller_ids), unique_in_order(product_ids), unique_in_order(categories)
        return Handoff(
            case_id, self.name, "coordinator_agent", self.question,
            facts=[
                Fact("order_status", order["order_status"], [f"order:{order_id}"]), Fact("item_count", len(items), evidence),
                Fact("item_ids", item_ids, evidence), Fact("seller_ids", seller_ids, evidence), Fact("seller_count", len(seller_ids), evidence),
                Fact("product_ids", product_ids, evidence), Fact("category_names", categories, evidence), Fact("category_count", len(categories), evidence),
                Fact("item_shipping_limits", json_safe(item_details), evidence), Fact("multi_item_order", len(items) >= 2, evidence),
                Fact("multi_seller_order", len(seller_ids) >= 2, evidence), Fact("multiple_categories", len(categories) >= 2, evidence),
            ], missing_facts=missing, conflicts=conflicts, recommended_next_step="Send item and product facts to coordinator agent.", claimed_order_id=order_id,
        )
