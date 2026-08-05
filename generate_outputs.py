from __future__ import annotations

import csv
import json
import zipfile
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
INPUT_DIR = ROOT / "input"
OUTPUT_DIR = ROOT / "output"
TRACE_PATH = ROOT / "trace.jsonl"
METADATA_PATH = ROOT / "metadata.json"
ZIP_PATH = ROOT / "output_submission.zip"

POLICY_VERSION = "EC_POLICY_V2"
MODEL_NAME = "no_llm_rule_based_agents"
MODEL_PARAMETER_SIZE = "0B"
FRAMEWORK = "Python 3 standard-library multi-agent pipeline"


def read_csv(name: str) -> list[dict[str, str]]:
    with (DATA_DIR / name).open("r", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def as_float(value: str | None) -> float:
    if value in (None, ""):
        return 0.0
    return float(value)


def parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.strptime(value, "%Y-%m-%d %H:%M:%S")


def hours_between(later: str | None, earlier: str | None) -> float | None:
    later_dt = parse_dt(later)
    earlier_dt = parse_dt(earlier)
    if later_dt is None or earlier_dt is None:
        return None
    return round((later_dt - earlier_dt).total_seconds() / 3600, 2)


def round_money(value: float) -> float:
    return round(value + 0.0, 2)


def unique_in_order(values: list[str | None], limit: int | None = None) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if not value or value in seen:
            continue
        seen.add(value)
        result.append(value)
        if limit is not None and len(result) >= limit:
            break
    return result


class DataStore:
    def __init__(self) -> None:
        self.orders = read_csv("olist_orders_dataset.csv")
        self.customers = read_csv("olist_customers_dataset.csv")
        self.items = read_csv("olist_order_items_dataset.csv")
        self.payments = read_csv("olist_order_payments_dataset.csv")
        self.products = read_csv("olist_products_dataset.csv")

        self.orders_by_id = {row["order_id"]: row for row in self.orders}
        self.customers_by_id = {row["customer_id"]: row for row in self.customers}
        self.products_by_id = {row["product_id"]: row for row in self.products}

        self.items_by_order: dict[str, list[dict[str, str]]] = defaultdict(list)
        for row in self.items:
            self.items_by_order[row["order_id"]].append(row)

        self.payments_by_order: dict[str, list[dict[str, str]]] = defaultdict(list)
        for row in self.payments:
            self.payments_by_order[row["order_id"]].append(row)

        self.orders_by_customer_unique: dict[str, list[dict[str, str]]] = defaultdict(list)
        for order in self.orders:
            customer = self.customers_by_id.get(order["customer_id"])
            if customer:
                self.orders_by_customer_unique[customer["customer_unique_id"]].append(order)


class CustomerAgent:
    def __init__(self, store: DataStore) -> None:
        self.store = store

    def analyze(self, order: dict[str, str]) -> dict[str, Any]:
        customer = self.store.customers_by_id.get(order["customer_id"], {})
        customer_unique_id = customer.get("customer_unique_id")
        related_order_ids: list[str] = []
        if customer_unique_id:
            related_order_ids = [
                related["order_id"]
                for related in self.store.orders_by_customer_unique[customer_unique_id]
                if related["order_id"] != order["order_id"]
            ][:5]
        return {
            "customer_unique_id": customer_unique_id,
            "related_order_ids": related_order_ids,
        }


class OrderProductAgent:
    def __init__(self, store: DataStore) -> None:
        self.store = store

    def analyze(self, order_id: str) -> dict[str, Any]:
        items = self.store.items_by_order.get(order_id, [])
        products = [self.store.products_by_id.get(item["product_id"], {}) for item in items]
        seller_ids = unique_in_order([item.get("seller_id") for item in items])
        product_ids = unique_in_order([item.get("product_id") for item in items], limit=5)
        category_names = unique_in_order(
            [product.get("product_category_name") for product in products], limit=5
        )
        return {
            "items": items,
            "products": products,
            "seller_ids": seller_ids,
            "product_ids": product_ids,
            "category_names": category_names,
            "item_total_brl": round_money(sum(as_float(item.get("price")) for item in items)),
            "freight_total_brl": round_money(
                sum(as_float(item.get("freight_value")) for item in items)
            ),
        }


class PaymentAgent:
    def __init__(self, store: DataStore) -> None:
        self.store = store

    def analyze(self, order_id: str, item_total: float, freight_total: float, has_items: bool) -> dict[str, Any]:
        payments = self.store.payments_by_order.get(order_id, [])
        payment_total = round_money(sum(as_float(payment.get("payment_value")) for payment in payments))
        expected_total = round_money(item_total + freight_total) if has_items else None
        difference = round_money(payment_total - expected_total) if expected_total is not None else None
        reconciled = abs(difference) <= 0.10 if difference is not None else None
        return {
            "payments": payments,
            "currency": "BRL",
            "item_total_brl": item_total,
            "freight_total_brl": freight_total,
            "expected_total_brl": expected_total,
            "payment_total_brl": payment_total,
            "difference_brl": difference,
            "reconciled": reconciled,
            "payment_types": unique_in_order([payment.get("payment_type") for payment in payments]),
        }


class DeliveryAgent:
    def analyze(self, order: dict[str, str], items: list[dict[str, str]]) -> dict[str, Any]:
        order_id = order["order_id"]
        delivered_at = order.get("order_delivered_customer_date") or None
        estimated_at = order.get("order_estimated_delivery_date") or None
        carrier_handoff_at = order.get("order_delivered_carrier_date") or None
        delivery_variance = hours_between(delivered_at, estimated_at)

        seller_limits: dict[str, str] = {}
        for item in items:
            seller_id = item["seller_id"]
            limit = item.get("shipping_limit_date")
            if not limit:
                continue
            if seller_id not in seller_limits or parse_dt(limit) < parse_dt(seller_limits[seller_id]):
                seller_limits[seller_id] = limit

        handoff_analysis: list[dict[str, Any]] = []
        late_seller_ids: list[str] = []
        for seller_id in unique_in_order([item.get("seller_id") for item in items]):
            shipping_limit = seller_limits.get(seller_id)
            variance = hours_between(carrier_handoff_at, shipping_limit)
            late_handoff = bool(variance is not None and variance > 0)
            if late_handoff:
                late_seller_ids.append(seller_id)
            handoff_analysis.append(
                {
                    "seller_id": seller_id,
                    "shipping_limit_at": shipping_limit,
                    "handoff_variance_hours": variance,
                    "late_handoff": late_handoff,
                }
            )

        return {
            "order_id": order_id,
            "delivered_at": delivered_at,
            "estimated_delivery_at": estimated_at,
            "carrier_handoff_at": carrier_handoff_at,
            "delivery_variance_hours": delivery_variance,
            "seller_handoff_analysis": handoff_analysis,
            "late_handoff_seller_ids": late_seller_ids,
        }


class PolicyAgent:
    def analyze(
        self,
        order: dict[str, str],
        order_product: dict[str, Any],
        payment: dict[str, Any],
        delivery: dict[str, Any],
        customer: dict[str, Any],
    ) -> dict[str, Any]:
        status = order.get("order_status")
        payment_total = payment["payment_total_brl"]
        payment_count = len(payment["payments"])
        item_count = len(order_product["items"])
        seller_count = len(order_product["seller_ids"])
        category_count = len(order_product["category_names"])
        repeat_customer = len(customer["related_order_ids"]) > 0
        delivery_late = bool(
            delivery["delivery_variance_hours"] is not None
            and delivery["delivery_variance_hours"] > 0
        )
        has_late_handoff = len(delivery["late_handoff_seller_ids"]) > 0
        reconciled = payment["reconciled"]

        if status == "canceled" and payment_total > 0:
            primary = "canceled_order_paid"
            root = "ORDER_CANCELED_AFTER_PAYMENT"
            refund = payment_total
            parties = [{"party_type": "platform", "party_id": "OLIST_PLATFORM"}]
        elif status == "unavailable" and payment_total > 0:
            primary = "unavailable_order_paid"
            root = "ORDER_UNAVAILABLE_AFTER_PAYMENT"
            refund = payment_total
            parties = [{"party_type": "platform", "party_id": "OLIST_PLATFORM"}]
        elif delivery_late and has_late_handoff:
            primary = "late_delivery_seller"
            root = "SELLER_HANDOFF_AFTER_LIMIT"
            refund = payment["freight_total_brl"]
            parties = [
                {"party_type": "seller", "party_id": seller_id}
                for seller_id in delivery["late_handoff_seller_ids"][:3]
            ]
        elif delivery_late:
            primary = "late_delivery_logistics"
            root = "CARRIER_DELIVERED_AFTER_ESTIMATE"
            refund = payment["freight_total_brl"]
            parties = [{"party_type": "logistics_provider", "party_id": "LOGISTICS_PROVIDER"}]
        elif payment_count >= 2 and reconciled is True:
            primary = "valid_split_payment"
            root = "MULTIPLE_PAYMENTS_RECONCILED"
            refund = 0.0
            parties = []
        else:
            primary = "unsupported_late_claim"
            root = "DELIVERY_WITHIN_ESTIMATE"
            refund = 0.0
            parties = []

        secondary: list[str] = []
        if item_count >= 2:
            secondary.append("multi_item_order")
        if seller_count >= 2:
            secondary.append("multi_seller_order")
        if payment_count >= 2:
            secondary.append("split_payment")
        if repeat_customer:
            secondary.append("repeat_customer")
        if category_count >= 2:
            secondary.append("multiple_categories")

        actions = self._actions(primary, secondary, refund)
        evidence = self._evidence(order["order_id"], order_product, payment, parties, root)
        return {
            "primary_issue": primary,
            "secondary_issues": secondary,
            "case_status": "action_required" if refund > 0 else "no_action",
            "confidence": self._confidence(primary, delivery, payment),
            "ranked_causes": [{"cause_code": root, "rank": 1}],
            "responsible_parties": parties,
            "recommended_refund_brl": round_money(refund),
            "resolution_actions": actions,
            "evidence_ids": evidence,
        }

    def _actions(self, primary: str, secondary: list[str], refund: float) -> list[str]:
        main_action = {
            "canceled_order_paid": "issue_full_refund",
            "unavailable_order_paid": "issue_full_refund",
            "late_delivery_seller": "refund_freight",
            "late_delivery_logistics": "refund_freight",
            "valid_split_payment": "explain_valid_split_payment",
            "unsupported_late_claim": "reject_late_refund",
        }[primary]
        actions = [main_action]
        if primary == "late_delivery_seller":
            actions.append("review_seller_handoff")
        elif primary == "late_delivery_logistics":
            actions.append("review_carrier_delay")
        if refund > 0:
            actions.append("verify_refund_completion")
        if "multi_seller_order" in secondary:
            actions.append("coordinate_multi_seller_case")
        if "split_payment" in secondary and primary != "valid_split_payment":
            actions.append("verify_payment_allocation")
        return actions[:5]

    def _evidence(
        self,
        order_id: str,
        order_product: dict[str, Any],
        payment: dict[str, Any],
        parties: list[dict[str, str]],
        root: str,
    ) -> list[str]:
        evidence = [f"order:{order_id}"]
        evidence.extend(
            f"item:{order_id}:{item['order_item_id']}" for item in order_product["items"]
        )
        evidence.extend(
            f"payment:{order_id}:{row['payment_sequential']}" for row in payment["payments"]
        )
        for party in parties:
            if party["party_type"] == "seller":
                evidence.append(f"seller:{party['party_id']}")
        evidence.append(f"policy:{root}")
        return evidence[:20]

    def _confidence(self, primary: str, delivery: dict[str, Any], payment: dict[str, Any]) -> float:
        if primary in {"canceled_order_paid", "unavailable_order_paid", "valid_split_payment"}:
            return 0.98
        if primary.startswith("late_delivery") and delivery["delivery_variance_hours"] is not None:
            return 0.96
        if payment["reconciled"] is True:
            return 0.94
        return 0.86


class VerifierAgent:
    REQUIRED_TOP_LEVEL = {
        "case_id",
        "case_assessment",
        "affected_entities",
        "customer_context",
        "product_context",
        "delivery_analysis",
        "payment_reconciliation",
        "root_cause_analysis",
        "evidence_ids",
        "financial_resolution",
        "resolution_actions",
    }

    LIMITS = {
        ("affected_entities", "order_ids"): 5,
        ("affected_entities", "item_ids"): 5,
        ("affected_entities", "seller_ids"): 3,
        ("affected_entities", "payment_ids"): 5,
        ("customer_context", "related_order_ids"): 5,
        ("product_context", "product_ids"): 5,
        ("product_context", "category_names"): 5,
        ("root_cause_analysis", "ranked_causes"): 3,
        ("root_cause_analysis", "responsible_parties"): 3,
    }

    def validate(self, result: dict[str, Any]) -> None:
        missing = self.REQUIRED_TOP_LEVEL - set(result)
        if missing:
            raise ValueError(f"{result.get('case_id')}: missing top-level keys {sorted(missing)}")
        confidence = result["case_assessment"]["confidence"]
        if not (0 <= confidence <= 1):
            raise ValueError(f"{result['case_id']}: confidence out of range")
        if len(result["evidence_ids"]) > 20:
            raise ValueError(f"{result['case_id']}: too many evidence ids")
        if len(result["resolution_actions"]) > 5:
            raise ValueError(f"{result['case_id']}: too many actions")
        for (section, field), limit in self.LIMITS.items():
            if len(result[section][field]) > limit:
                raise ValueError(f"{result['case_id']}: {section}.{field} exceeds {limit}")


class CoordinatorAgent:
    def __init__(self, store: DataStore) -> None:
        self.store = store
        self.customer_agent = CustomerAgent(store)
        self.order_product_agent = OrderProductAgent(store)
        self.payment_agent = PaymentAgent(store)
        self.delivery_agent = DeliveryAgent()
        self.policy_agent = PolicyAgent()
        self.verifier_agent = VerifierAgent()

    def run_case(self, case_input: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
        case_id = case_input["case_id"]
        order_id = case_input["customer_request"]["claimed_order_id"]
        order = self.store.orders_by_id.get(order_id)
        if order is None:
            raise ValueError(f"{case_id}: claimed_order_id not found: {order_id}")

        customer = self.customer_agent.analyze(order)
        order_product = self.order_product_agent.analyze(order_id)
        payment = self.payment_agent.analyze(
            order_id,
            order_product["item_total_brl"],
            order_product["freight_total_brl"],
            has_items=len(order_product["items"]) > 0,
        )
        delivery = self.delivery_agent.analyze(order, order_product["items"])
        policy = self.policy_agent.analyze(order, order_product, payment, delivery, customer)

        item_ids = [f"{order_id}:{item['order_item_id']}" for item in order_product["items"]][:5]
        payment_ids = [
            f"{order_id}:{payment_row['payment_sequential']}"
            for payment_row in payment["payments"]
        ][:5]

        result = {
            "case_id": case_id,
            "case_assessment": {
                "primary_issue": policy["primary_issue"],
                "secondary_issues": policy["secondary_issues"],
                "case_status": policy["case_status"],
                "confidence": policy["confidence"],
            },
            "affected_entities": {
                "order_ids": [order_id],
                "item_ids": item_ids,
                "seller_ids": order_product["seller_ids"][:3],
                "payment_ids": payment_ids,
            },
            "customer_context": customer,
            "product_context": {
                "product_ids": order_product["product_ids"],
                "category_names": order_product["category_names"],
            },
            "delivery_analysis": {
                "delivered_at": delivery["delivered_at"],
                "estimated_delivery_at": delivery["estimated_delivery_at"],
                "carrier_handoff_at": delivery["carrier_handoff_at"],
                "delivery_variance_hours": delivery["delivery_variance_hours"],
                "seller_handoff_analysis": delivery["seller_handoff_analysis"],
                "late_handoff_seller_ids": delivery["late_handoff_seller_ids"][:3],
            },
            "payment_reconciliation": {
                "currency": payment["currency"],
                "item_total_brl": payment["item_total_brl"],
                "freight_total_brl": payment["freight_total_brl"],
                "expected_total_brl": payment["expected_total_brl"],
                "payment_total_brl": payment["payment_total_brl"],
                "difference_brl": payment["difference_brl"],
                "reconciled": payment["reconciled"],
                "payment_types": payment["payment_types"],
            },
            "root_cause_analysis": {
                "ranked_causes": policy["ranked_causes"],
                "responsible_parties": policy["responsible_parties"],
            },
            "evidence_ids": policy["evidence_ids"],
            "financial_resolution": {
                "currency": "BRL",
                "recommended_refund_brl": policy["recommended_refund_brl"],
            },
            "resolution_actions": policy["resolution_actions"],
        }
        self.verifier_agent.validate(result)
        trace = {
            "case_id": case_id,
            "claimed_order_id": order_id,
            "policy_version": case_input.get("policy_version"),
            "agents": [
                "CoordinatorAgent",
                "CustomerAgent",
                "OrderProductAgent",
                "PaymentAgent",
                "DeliveryAgent",
                "PolicyAgent",
                "VerifierAgent",
            ],
            "primary_issue": policy["primary_issue"],
            "secondary_issues": policy["secondary_issues"],
            "case_status": policy["case_status"],
            "recommended_refund_brl": policy["recommended_refund_brl"],
            "evidence_count": len(policy["evidence_ids"]),
        }
        return result, trace


def write_metadata(case_count: int) -> None:
    metadata = {
        "model": MODEL_NAME,
        "parameter_size": MODEL_PARAMETER_SIZE,
        "framework": FRAMEWORK,
        "runtime": "local Python rule engine",
        "policy_version": POLICY_VERSION,
        "uses_external_api": False,
        "input_cases": case_count,
        "output_schema": "README.md section 6",
        "agent_model_compliance": "No LLM was called; all agents are deterministic code, so the effective model parameter size is 0B <= 10B.",
    }
    METADATA_PATH.write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_zip() -> None:
    json_files = sorted(OUTPUT_DIR.glob("EC_*.json"))
    with zipfile.ZipFile(ZIP_PATH, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for path in json_files:
            zf.write(path, arcname=path.name)


def main() -> None:
    store = DataStore()
    coordinator = CoordinatorAgent(store)
    OUTPUT_DIR.mkdir(exist_ok=True)

    input_files = sorted(INPUT_DIR.glob("EC_*.json"))
    traces: list[dict[str, Any]] = []
    for input_path in input_files:
        case_input = json.loads(input_path.read_text(encoding="utf-8"))
        result, trace = coordinator.run_case(case_input)
        output_path = OUTPUT_DIR / input_path.name
        output_path.write_text(
            json.dumps(result, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        traces.append(trace)

    TRACE_PATH.write_text(
        "".join(json.dumps(trace, ensure_ascii=False) + "\n" for trace in traces),
        encoding="utf-8",
    )
    write_metadata(len(input_files))
    write_zip()
    print(f"Generated {len(input_files)} output JSON files")
    print(f"Wrote {TRACE_PATH.name}, {METADATA_PATH.name}, and {ZIP_PATH.name}")


if __name__ == "__main__":
    main()
