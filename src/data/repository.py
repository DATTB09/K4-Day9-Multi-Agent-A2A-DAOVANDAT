"""Stable, deterministic queries over normalized Olist CSV facts."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from src.data.loader import CSV_SCHEMAS, load_csvs
from src.data.normalizers import round_business


def _unique_in_order(rows: list[dict[str, Any]], key: str) -> list[dict[str, Any]]:
    seen: dict[str, None] = {}
    result: list[dict[str, Any]] = []
    for row in rows:
        identifier = row.get(key)
        if identifier is not None and identifier not in seen:
            seen[identifier] = None
            result.append(row)
    return result


class OlistRepository:
    def __init__(self, data_dir: Path | None = None) -> None:
        # Geolocation is not used by any repository query.  Avoid eagerly
        # normalizing its million-plus rows when starting the case pipeline.
        self.data = load_csvs(data_dir, datasets=set(CSV_SCHEMAS) - {"geolocation"})
        self.orders_by_id = {row["order_id"]: row for row in self.data["orders"]}
        self.customers_by_id = {row["customer_id"]: row for row in self.data["customers"]}
        self.products_by_id = {row["product_id"]: row for row in self.data["products"]}
        self.sellers_by_id = {row["seller_id"]: row for row in self.data["sellers"]}
        self.categories_by_name = {row["product_category_name"]: row for row in self.data["category_translation"]}
        self.items_by_order: dict[str, list[dict[str, Any]]] = defaultdict(list)
        self.payments_by_order: dict[str, list[dict[str, Any]]] = defaultdict(list)
        self.reviews_by_order: dict[str, list[dict[str, Any]]] = defaultdict(list)
        self.orders_by_customer_unique: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for row in self.data["items"]: self.items_by_order[row["order_id"]].append(row)
        for row in self.data["payments"]: self.payments_by_order[row["order_id"]].append(row)
        for row in self.data["reviews"]: self.reviews_by_order[row["order_id"]].append(row)
        for order in self.data["orders"]:
            customer = self.customers_by_id.get(order["customer_id"])
            if customer and customer["customer_unique_id"]:
                self.orders_by_customer_unique[customer["customer_unique_id"]].append(order)

    def get_order(self, order_id: str) -> dict[str, Any] | None:
        return self.orders_by_id.get(order_id)

    def get_order_items(self, order_id: str) -> list[dict[str, Any]]:
        return sorted(self.items_by_order.get(order_id, []), key=lambda row: row["order_item_id"] or 0)

    def get_order_payments(self, order_id: str) -> list[dict[str, Any]]:
        return sorted(self.payments_by_order.get(order_id, []), key=lambda row: row["payment_sequential"] or 0)

    def get_order_reviews(self, order_id: str) -> list[dict[str, Any]]:
        return list(self.reviews_by_order.get(order_id, []))

    def get_customer_by_customer_id(self, customer_id: str) -> dict[str, Any] | None:
        return self.customers_by_id.get(customer_id)

    def get_related_orders(self, customer_unique_id: str, exclude_order_id: str | None = None) -> list[str]:
        orders = self.orders_by_customer_unique.get(customer_unique_id, [])
        # Stable choice: purchase timestamp ascending, then order_id; missing timestamps sort last.
        ordered = sorted(orders, key=lambda row: (row["order_purchase_timestamp"] is None, row["order_purchase_timestamp"] or datetime.max, row["order_id"]))
        return [row["order_id"] for row in ordered if row["order_id"] != exclude_order_id]

    def get_customer_context_for_order(self, order_id: str) -> dict[str, Any] | None:
        order = self.get_order(order_id)
        if order is None: return None
        customer = self.get_customer_by_customer_id(order["customer_id"])
        if customer is None: return {"customer": None, "customer_unique_id": None, "related_order_ids": []}
        unique_id = customer["customer_unique_id"]
        return {"customer": customer, "customer_unique_id": unique_id, "related_order_ids": self.get_related_orders(unique_id, order_id) if unique_id else []}

    def get_product(self, product_id: str) -> dict[str, Any] | None:
        return self.products_by_id.get(product_id)

    def get_product_category(self, product_id: str) -> dict[str, Any] | None:
        product = self.get_product(product_id)
        if not product or not product["product_category_name"]: return None
        category_name = product["product_category_name"]
        translation = self.categories_by_name.get(category_name)
        return {"product_category_name": category_name, "product_category_name_english": translation["product_category_name_english"] if translation else None}

    def get_seller(self, seller_id: str) -> dict[str, Any] | None:
        return self.sellers_by_id.get(seller_id)

    def get_complete_order_context(self, order_id: str) -> dict[str, Any] | None:
        order = self.get_order(order_id)
        if order is None: return None
        customer_context = self.get_customer_context_for_order(order_id)
        items = self.get_order_items(order_id)
        products = _unique_in_order([product for item in items if (product := self.get_product(item["product_id"]))], "product_id")
        sellers = _unique_in_order([seller for item in items if (seller := self.get_seller(item["seller_id"]))], "seller_id")
        categories = _unique_in_order([category for item in items if (category := self.get_product_category(item["product_id"]))], "product_category_name")
        return {
            "order": order, "customer": customer_context["customer"] if customer_context else None,
            "customer_unique_id": customer_context["customer_unique_id"] if customer_context else None,
            "related_order_ids": customer_context["related_order_ids"] if customer_context else [],
            "items": items, "payments": self.get_order_payments(order_id), "products": products,
            "categories": categories, "sellers": sellers, "reviews": self.get_order_reviews(order_id),
        }


def calculate_item_total(items: list[dict[str, Any]]) -> float:
    return round_business(sum(((item.get("price") or Decimal("0")) for item in items), Decimal("0"))) or 0.0


def calculate_freight_total(items: list[dict[str, Any]]) -> float:
    return round_business(sum(((item.get("freight_value") or Decimal("0")) for item in items), Decimal("0"))) or 0.0


def calculate_payment_total(payments: list[dict[str, Any]]) -> float:
    return round_business(sum(((payment.get("payment_value") or Decimal("0")) for payment in payments), Decimal("0"))) or 0.0


def calculate_expected_total(items: list[dict[str, Any]]) -> float | None:
    if not items: return None
    return round_business(sum((((item.get("price") or Decimal("0")) + (item.get("freight_value") or Decimal("0"))) for item in items), Decimal("0")))


def calculate_payment_difference(items: list[dict[str, Any]], payments: list[dict[str, Any]]) -> float | None:
    expected = calculate_expected_total(items)
    if expected is None: return None
    return round_business(Decimal(str(calculate_payment_total(payments))) - Decimal(str(expected)))


def is_payment_reconciled(items: list[dict[str, Any]], payments: list[dict[str, Any]], tolerance: float = 0.10) -> bool | None:
    difference = calculate_payment_difference(items, payments)
    return None if difference is None else abs(Decimal(str(difference))) <= Decimal(str(tolerance))


def calculate_delivery_variance_hours(order: dict[str, Any]) -> float | None:
    delivered = order.get("order_delivered_customer_date")
    estimated = order.get("order_estimated_delivery_date")
    return None if not delivered or not estimated else round_business(Decimal((delivered - estimated).total_seconds()) / Decimal("3600"))


def calculate_handoff_variance_hours(order: dict[str, Any], item: dict[str, Any]) -> float | None:
    handoff = order.get("order_delivered_carrier_date")
    limit = item.get("shipping_limit_date")
    return None if not handoff or not limit else round_business(Decimal((handoff - limit).total_seconds()) / Decimal("3600"))
