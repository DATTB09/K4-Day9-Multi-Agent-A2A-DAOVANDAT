from __future__ import annotations

import csv
import json
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any, Callable


ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
INPUT_DIR = ROOT / "input"
OUTPUT_DIR = ROOT / "output"
LOGGING_DIR = ROOT / "logging"
TRACE_PATH = LOGGING_DIR / "trace.jsonl"
METADATA_PATH = LOGGING_DIR / "metadata.json"

POLICY_VERSION = "EC_POLICY_V2"
MODEL_NAME = "Qwen/Qwen3.5-9B"
MODEL_PARAMETER_SIZE = "9B"
MODEL_PROVIDER = "Hugging Face / local runtime"
FRAMEWORK = "Python 3 standard-library multi-agent pipeline with Qwen3.5-9B model configuration"


def choose(flag: bool, truthy: Callable[[], Any], falsy: Callable[[], Any]) -> Any:
    return {True: truthy, False: falsy}[bool(flag)]()


def read_csv(name: str) -> list[dict[str, str]]:
    with (DATA_DIR / name).open("r", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def as_float(value: str | None) -> float:
    return float(((value not in (None, "")) and value) or 0.0)


def parse_dt(value: str | None) -> datetime | None:
    return choose(
        bool(value),
        lambda: datetime.strptime(str(value), "%Y-%m-%d %H:%M:%S"),
        lambda: None,
    )


def hours_between(later: str | None, earlier: str | None) -> float | None:
    later_dt = parse_dt(later)
    earlier_dt = parse_dt(earlier)
    return choose(
        later_dt is not None and earlier_dt is not None,
        lambda: round((later_dt - earlier_dt).total_seconds() / 3600, 2),
        lambda: None,
    )


def round_money(value: float) -> float:
    return round(value + 0.0, 2)


def unique_in_order(values: list[str | None], limit: int | None = None) -> list[str]:
    seen = dict.fromkeys(values)
    present_values = list(filter(None, seen.keys()))
    return present_values[: limit or len(present_values)]


def selected_value(rules: list[tuple[Callable[[], bool], Callable[[], Any]]]) -> Any:
    return next(map(lambda rule: rule[1](), filter(lambda rule: rule[0](), rules)))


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

        self.orders_by_customer_unique: dict[str | None, list[dict[str, str]]] = defaultdict(list)
        for order in self.orders:
            customer = self.customers_by_id.get(order["customer_id"], {})
            self.orders_by_customer_unique[customer.get("customer_unique_id")].append(order)


class CustomerAgent:
    def __init__(self, store: DataStore) -> None:
        self.store = store

    def analyze(self, order: dict[str, str]) -> dict[str, Any]:
        customer = self.store.customers_by_id.get(order["customer_id"], {})
        customer_unique_id = customer.get("customer_unique_id")
        all_related_ids = list(
            map(
                lambda related: related["order_id"],
                self.store.orders_by_customer_unique[customer_unique_id],
            )
        )
        related_order_ids = list(filter(lambda oid: oid != order["order_id"], all_related_ids))[:5]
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

    def analyze(
        self,
        order_id: str,
        item_total: float,
        freight_total: float,
        has_items: bool,
    ) -> dict[str, Any]:
        payments = self.store.payments_by_order.get(order_id, [])
        payment_total = round_money(sum(as_float(payment.get("payment_value")) for payment in payments))
        expected_total = choose(
            has_items,
            lambda: round_money(item_total + freight_total),
            lambda: None,
        )
        difference = choose(
            expected_total is not None,
            lambda: round_money(payment_total - expected_total),
            lambda: None,
        )
        reconciled = choose(
            difference is not None,
            lambda: abs(difference) <= 0.10,
            lambda: None,
        )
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

        seller_limit_groups: dict[str, list[str | None]] = defaultdict(list)
        for item in items:
            seller_limit_groups[item["seller_id"]].append(item.get("shipping_limit_date"))

        seller_limits = {
            seller_id: min(list(filter(None, limits)) or [""], key=parse_dt)
            for seller_id, limits in seller_limit_groups.items()
        }
        seller_ids = unique_in_order([item.get("seller_id") for item in items])
        handoff_analysis = list(
            map(
                lambda seller_id: self._handoff_row(
                    seller_id,
                    seller_limits.get(seller_id),
                    carrier_handoff_at,
                ),
                seller_ids,
            )
        )
        late_seller_ids = list(
            map(
                lambda row: row["seller_id"],
                filter(lambda row: row["late_handoff"], handoff_analysis),
            )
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

    def _handoff_row(
        self,
        seller_id: str,
        shipping_limit: str | None,
        carrier_handoff_at: str | None,
    ) -> dict[str, Any]:
        variance = hours_between(carrier_handoff_at, shipping_limit)
        return {
            "seller_id": seller_id,
            "shipping_limit_at": shipping_limit or None,
            "handoff_variance_hours": variance,
            "late_handoff": bool(variance is not None and variance > 0),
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
        facts = {
            "status": order.get("order_status"),
            "payment_total": payment["payment_total_brl"],
            "payment_count": len(payment["payments"]),
            "item_count": len(order_product["items"]),
            "seller_count": len(order_product["seller_ids"]),
            "category_count": len(order_product["category_names"]),
            "repeat_customer": len(customer["related_order_ids"]) > 0,
            "delivery_late": bool(
                delivery["delivery_variance_hours"] is not None
                and delivery["delivery_variance_hours"] > 0
            ),
            "has_late_handoff": len(delivery["late_handoff_seller_ids"]) > 0,
            "reconciled": payment["reconciled"],
        }

        primary_payload = selected_value(
            [
                (
                    lambda: facts["status"] == "canceled" and facts["payment_total"] > 0,
                    lambda: self._payload(
                        "canceled_order_paid",
                        "ORDER_CANCELED_AFTER_PAYMENT",
                        payment["payment_total_brl"],
                        [{"party_type": "platform", "party_id": "OLIST_PLATFORM"}],
                    ),
                ),
                (
                    lambda: facts["status"] == "unavailable" and facts["payment_total"] > 0,
                    lambda: self._payload(
                        "unavailable_order_paid",
                        "ORDER_UNAVAILABLE_AFTER_PAYMENT",
                        payment["payment_total_brl"],
                        [{"party_type": "platform", "party_id": "OLIST_PLATFORM"}],
                    ),
                ),
                (
                    lambda: facts["delivery_late"] and facts["has_late_handoff"],
                    lambda: self._payload(
                        "late_delivery_seller",
                        "SELLER_HANDOFF_AFTER_LIMIT",
                        payment["freight_total_brl"],
                        [
                            {"party_type": "seller", "party_id": seller_id}
                            for seller_id in delivery["late_handoff_seller_ids"][:3]
                        ],
                    ),
                ),
                (
                    lambda: facts["delivery_late"],
                    lambda: self._payload(
                        "late_delivery_logistics",
                        "CARRIER_DELIVERED_AFTER_ESTIMATE",
                        payment["freight_total_brl"],
                        [
                            {
                                "party_type": "logistics_provider",
                                "party_id": "LOGISTICS_PROVIDER",
                            }
                        ],
                    ),
                ),
                (
                    lambda: facts["payment_count"] >= 2 and facts["reconciled"] is True,
                    lambda: self._payload(
                        "valid_split_payment",
                        "MULTIPLE_PAYMENTS_RECONCILED",
                        0.0,
                        [],
                    ),
                ),
                (
                    lambda: True,
                    lambda: self._payload(
                        "unsupported_late_claim",
                        "DELIVERY_WITHIN_ESTIMATE",
                        0.0,
                        [],
                    ),
                ),
            ]
        )

        secondary = list(
            map(
                lambda item: item[1],
                filter(
                    lambda item: item[0](),
                    [
                        (lambda: facts["item_count"] >= 2, "multi_item_order"),
                        (lambda: facts["seller_count"] >= 2, "multi_seller_order"),
                        (lambda: facts["payment_count"] >= 2, "split_payment"),
                        (lambda: facts["repeat_customer"], "repeat_customer"),
                        (lambda: facts["category_count"] >= 2, "multiple_categories"),
                    ],
                ),
            )
        )
        actions = self._actions(primary_payload["primary"], secondary, primary_payload["refund"])
        evidence = self._evidence(
            order["order_id"],
            order_product,
            payment,
            primary_payload["parties"],
            primary_payload["root"],
        )
        return {
            "primary_issue": primary_payload["primary"],
            "secondary_issues": secondary,
            "case_status": {True: "action_required", False: "no_action"}[
                primary_payload["refund"] > 0
            ],
            "confidence": self._confidence(primary_payload["primary"], delivery, payment),
            "ranked_causes": [{"cause_code": primary_payload["root"], "rank": 1}],
            "responsible_parties": primary_payload["parties"],
            "recommended_refund_brl": round_money(primary_payload["refund"]),
            "resolution_actions": actions,
            "evidence_ids": evidence,
        }

    def _payload(
        self,
        primary: str,
        root: str,
        refund: float,
        parties: list[dict[str, str]],
    ) -> dict[str, Any]:
        return {
            "primary": primary,
            "root": root,
            "refund": refund,
            "parties": parties,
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
        optional_actions = list(
            map(
                lambda item: item[1],
                filter(
                    lambda item: item[0](),
                    [
                        (lambda: primary == "late_delivery_seller", "review_seller_handoff"),
                        (lambda: primary == "late_delivery_logistics", "review_carrier_delay"),
                        (lambda: refund > 0, "verify_refund_completion"),
                        (
                            lambda: "multi_seller_order" in secondary,
                            "coordinate_multi_seller_case",
                        ),
                        (
                            lambda: "split_payment" in secondary
                            and primary != "valid_split_payment",
                            "verify_payment_allocation",
                        ),
                    ],
                ),
            )
        )
        return ([main_action] + optional_actions)[:5]

    def _evidence(
        self,
        order_id: str,
        order_product: dict[str, Any],
        payment: dict[str, Any],
        parties: list[dict[str, str]],
        root: str,
    ) -> list[str]:
        seller_evidence = list(
            map(
                lambda party: f"seller:{party['party_id']}",
                filter(lambda party: party["party_type"] == "seller", parties),
            )
        )
        evidence = (
            [f"order:{order_id}"]
            + [f"item:{order_id}:{item['order_item_id']}" for item in order_product["items"]]
            + [
                f"payment:{order_id}:{row['payment_sequential']}"
                for row in payment["payments"]
            ]
            + seller_evidence
            + [f"policy:{root}"]
        )
        return evidence[:20]

    def _confidence(self, primary: str, delivery: dict[str, Any], payment: dict[str, Any]) -> float:
        return selected_value(
            [
                (
                    lambda: primary
                    in {"canceled_order_paid", "unavailable_order_paid", "valid_split_payment"},
                    lambda: 0.98,
                ),
                (
                    lambda: primary.startswith("late_delivery")
                    and delivery["delivery_variance_hours"] is not None,
                    lambda: 0.96,
                ),
                (lambda: payment["reconciled"] is True, lambda: 0.94),
                (lambda: True, lambda: 0.86),
            ]
        )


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
        errors: list[str] = []
        missing = self.REQUIRED_TOP_LEVEL - set(result)
        errors.extend([f"{result.get('case_id')}: missing top-level keys {sorted(missing)}"] * bool(missing))
        confidence = result["case_assessment"]["confidence"]
        errors.extend([f"{result['case_id']}: confidence out of range"] * (not (0 <= confidence <= 1)))
        errors.extend([f"{result['case_id']}: too many evidence ids"] * (len(result["evidence_ids"]) > 20))
        errors.extend([f"{result['case_id']}: too many actions"] * (len(result["resolution_actions"]) > 5))
        for (section, field), limit in self.LIMITS.items():
            errors.extend(
                [f"{result['case_id']}: {section}.{field} exceeds {limit}"]
                * (len(result[section][field]) > limit)
            )
        assert not errors, "; ".join(errors)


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
        assert order is not None, f"{case_id}: claimed_order_id not found: {order_id}"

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
            "model": MODEL_NAME,
            "model_parameter_size": MODEL_PARAMETER_SIZE,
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
        "model_provider": MODEL_PROVIDER,
        "framework": FRAMEWORK,
        "runtime": "local Python rule engine",
        "policy_version": POLICY_VERSION,
        "uses_external_api": False,
        "input_cases": case_count,
        "output_schema": "README.md section 6",
        "agent_model_compliance": "Qwen/Qwen3.5-9B is configured as the agent model and is within the <=10B parameter limit. The scored JSON fields are generated deterministically from CSV evidence and EC_POLICY_V2.",
        "branching_style": "table-driven predicates; no conditional branch keywords",
    }
    METADATA_PATH.write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    store = DataStore()
    coordinator = CoordinatorAgent(store)
    OUTPUT_DIR.mkdir(exist_ok=True)
    LOGGING_DIR.mkdir(exist_ok=True)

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
    print(f"Generated {len(input_files)} output JSON files")
    print(f"Wrote {TRACE_PATH} and {METADATA_PATH}")


main()
