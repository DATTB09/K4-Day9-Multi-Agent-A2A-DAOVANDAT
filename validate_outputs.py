#!/usr/bin/env python3
"""Validate K4 EC_POLICY_V2 dispute-resolution output JSON files.

This validator intentionally checks only the output contract stated in README.md.
It does not inspect Olist CSV data and does not apply business-policy eligibility
rules to a case; those belong to the processing and data-verification stages.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any


CASE_FILE_RE = re.compile(r"^EC_(?:00[1-9]|0[1-4][0-9]|050)\.json$")
CASE_ID_RE = re.compile(r"^EC_(?:00[1-9]|0[1-4][0-9]|050)$")
TIMESTAMP_RE = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")
EVIDENCE_RE = re.compile(
    r"^(?:order:[^:\s]+|item:[^:\s]+:[^:\s]+|payment:[^:\s]+:[^:\s]+|seller:[^:\s]+|policy:(?:"
    r"SELLER_HANDOFF_AFTER_LIMIT|CARRIER_DELIVERED_AFTER_ESTIMATE|ORDER_CANCELED_AFTER_PAYMENT|"
    r"ORDER_UNAVAILABLE_AFTER_PAYMENT|MULTIPLE_PAYMENTS_RECONCILED|DELIVERY_WITHIN_ESTIMATE))$"
)

PRIMARY_ISSUES = {
    "canceled_order_paid", "unavailable_order_paid", "late_delivery_seller",
    "late_delivery_logistics", "valid_split_payment", "unsupported_late_claim",
}
SECONDARY_ORDER = {
    "multi_item_order": 0, "multi_seller_order": 1, "split_payment": 2,
    "repeat_customer": 3, "multiple_categories": 4,
}
PRIMARY_ACTIONS = {
    "issue_full_refund", "refund_freight", "explain_valid_split_payment", "reject_late_refund",
}
ACTION_ORDER = {
    **{action: 0 for action in PRIMARY_ACTIONS},
    "review_seller_handoff": 1, "review_carrier_delay": 1,
    "verify_refund_completion": 2, "coordinate_multi_seller_case": 3,
    "verify_payment_allocation": 4,
}
ROOT_CAUSES = {
    "SELLER_HANDOFF_AFTER_LIMIT", "CARRIER_DELIVERED_AFTER_ESTIMATE",
    "ORDER_CANCELED_AFTER_PAYMENT", "ORDER_UNAVAILABLE_AFTER_PAYMENT",
    "MULTIPLE_PAYMENTS_RECONCILED", "DELIVERY_WITHIN_ESTIMATE",
}
PARTY_TYPES = {"seller", "logistics_provider", "platform"}


@dataclass
class ValidationError:
    path: str
    message: str

    def __str__(self) -> str:
        return f"{self.path}: {self.message}"


class Validator:
    def __init__(self) -> None:
        self.errors: list[ValidationError] = []

    def error(self, path: str, message: str) -> None:
        self.errors.append(ValidationError(path, message))

    def object(self, value: Any, path: str, fields: set[str]) -> bool:
        if not isinstance(value, dict):
            self.error(path, "must be an object")
            return False
        missing = fields - value.keys()
        extra = value.keys() - fields
        for key in sorted(missing):
            self.error(path, f"missing required field '{key}'")
        for key in sorted(extra):
            self.error(path, f"unexpected field '{key}'")
        return not missing and not extra

    def string(self, value: Any, path: str, *, pattern: re.Pattern[str] | None = None,
               enum: set[str] | None = None) -> bool:
        if not isinstance(value, str):
            self.error(path, "must be a string")
            return False
        if pattern and not pattern.fullmatch(value):
            self.error(path, "has invalid format")
        if enum is not None and value not in enum:
            self.error(path, f"must be one of: {', '.join(sorted(enum))}")
        return True

    def number(self, value: Any, path: str, *, rounded: bool = False) -> bool:
        if isinstance(value, bool) or not isinstance(value, (int, Decimal, float)):
            self.error(path, "must be a number")
            return False
        if isinstance(value, float) and not math.isfinite(value):
            self.error(path, "must be finite (not NaN or Infinity)")
            return False
        decimal = Decimal(str(value))
        if not decimal.is_finite():
            self.error(path, "must be finite (not NaN or Infinity)")
            return False
        if rounded and decimal.as_tuple().exponent < -2:
            self.error(path, "must be rounded to at most 2 decimal places")
        return True

    def boolean(self, value: Any, path: str) -> bool:
        if not isinstance(value, bool):
            self.error(path, "must be a boolean")
            return False
        return True

    def array(self, value: Any, path: str, maximum: int | None, item_check: Any) -> None:
        if not isinstance(value, list):
            self.error(path, "must be an array")
            return
        if maximum is not None and len(value) > maximum:
            self.error(path, f"must contain at most {maximum} items")
        for index, item in enumerate(value):
            item_check(item, f"{path}[{index}]")

    def nullable_timestamp(self, value: Any, path: str) -> None:
        if value is None:
            return
        if value == "":
            self.error(path, "must use null, not an empty string, when the timestamp is absent")
            return
        self.string(value, path, pattern=TIMESTAMP_RE)

    def nullable_calculation(self, value: Any, path: str, *, boolean: bool = False) -> None:
        if value is None:
            return
        if value == "":
            self.error(path, "must use null, not an empty string, when the value is absent")
            return
        if boolean:
            self.boolean(value, path)
        else:
            self.number(value, path, rounded=True)

    def validate(self, data: Any) -> list[ValidationError]:
        top_fields = {
            "case_id", "case_assessment", "affected_entities", "customer_context",
            "product_context", "delivery_analysis", "payment_reconciliation",
            "root_cause_analysis", "evidence_ids", "financial_resolution", "resolution_actions",
        }
        if not self.object(data, "$", top_fields):
            return self.errors

        self.string(data["case_id"], "$.case_id", pattern=CASE_ID_RE)
        self._case_assessment(data["case_assessment"])
        self._affected_entities(data["affected_entities"])
        self._customer_context(data["customer_context"])
        self._product_context(data["product_context"])
        self._delivery_analysis(data["delivery_analysis"])
        self._payment_reconciliation(data["payment_reconciliation"])
        self._no_item_row_rules(data)
        self._root_cause_analysis(data["root_cause_analysis"])
        self.array(data["evidence_ids"], "$.evidence_ids", 20,
                   lambda value, path: self.string(value, path, pattern=EVIDENCE_RE))
        self._financial_resolution(data["financial_resolution"])
        primary_issue = data["case_assessment"].get("primary_issue") if isinstance(data["case_assessment"], dict) else None
        self._resolution_actions(data["resolution_actions"], primary_issue)
        return self.errors

    def _case_assessment(self, value: Any) -> None:
        fields = {"primary_issue", "secondary_issues", "case_status", "confidence"}
        if not self.object(value, "$.case_assessment", fields): return
        self.string(value["primary_issue"], "$.case_assessment.primary_issue", enum=PRIMARY_ISSUES)
        self.array(value["secondary_issues"], "$.case_assessment.secondary_issues", None,
                   lambda item, path: self.string(item, path, enum=set(SECONDARY_ORDER)))
        if isinstance(value["secondary_issues"], list):
            ranks = [SECONDARY_ORDER[item] for item in value["secondary_issues"] if item in SECONDARY_ORDER]
            if ranks != sorted(ranks): self.error("$.case_assessment.secondary_issues", "must follow README business order")
        self.string(value["case_status"], "$.case_assessment.case_status", enum={"action_required", "no_action"})
        if self.number(value["confidence"], "$.case_assessment.confidence"):
            confidence = Decimal(str(value["confidence"]))
            if not Decimal("0") <= confidence <= Decimal("1"):
                self.error("$.case_assessment.confidence", "must be within [0, 1]")

    def _affected_entities(self, value: Any) -> None:
        fields = {"order_ids", "item_ids", "seller_ids", "payment_ids"}
        if not self.object(value, "$.affected_entities", fields): return
        for key, maximum in (("order_ids", 5), ("item_ids", 5), ("seller_ids", 3), ("payment_ids", 5)):
            self.array(value[key], f"$.affected_entities.{key}", maximum, self.string)

    def _customer_context(self, value: Any) -> None:
        fields = {"customer_unique_id", "related_order_ids"}
        if not self.object(value, "$.customer_context", fields): return
        self.string(value["customer_unique_id"], "$.customer_context.customer_unique_id")
        self.array(value["related_order_ids"], "$.customer_context.related_order_ids", 5, self.string)

    def _product_context(self, value: Any) -> None:
        fields = {"product_ids", "category_names"}
        if not self.object(value, "$.product_context", fields): return
        self.array(value["product_ids"], "$.product_context.product_ids", 5, self.string)
        self.array(value["category_names"], "$.product_context.category_names", 5, self.string)

    def _delivery_analysis(self, value: Any) -> None:
        fields = {"delivered_at", "estimated_delivery_at", "carrier_handoff_at", "delivery_variance_hours", "seller_handoff_analysis", "late_handoff_seller_ids"}
        if not self.object(value, "$.delivery_analysis", fields): return
        for key in ("delivered_at", "estimated_delivery_at", "carrier_handoff_at"):
            self.nullable_timestamp(value[key], f"$.delivery_analysis.{key}")
        self.nullable_calculation(value["delivery_variance_hours"], "$.delivery_analysis.delivery_variance_hours")
        def handoff(item: Any, path: str) -> None:
            fields = {"seller_id", "shipping_limit_at", "handoff_variance_hours", "late_handoff"}
            if not self.object(item, path, fields): return
            self.string(item["seller_id"], f"{path}.seller_id")
            self.nullable_timestamp(item["shipping_limit_at"], f"{path}.shipping_limit_at")
            self.nullable_calculation(item["handoff_variance_hours"], f"{path}.handoff_variance_hours")
            self.boolean(item["late_handoff"], f"{path}.late_handoff")
        self.array(value["seller_handoff_analysis"], "$.delivery_analysis.seller_handoff_analysis", None, handoff)
        self.array(value["late_handoff_seller_ids"], "$.delivery_analysis.late_handoff_seller_ids", 3, self.string)

    def _payment_reconciliation(self, value: Any) -> None:
        fields = {"currency", "item_total_brl", "freight_total_brl", "expected_total_brl", "payment_total_brl", "difference_brl", "reconciled", "payment_types"}
        if not self.object(value, "$.payment_reconciliation", fields): return
        self.string(value["currency"], "$.payment_reconciliation.currency", enum={"BRL"})
        for key in ("item_total_brl", "freight_total_brl", "payment_total_brl"):
            self.number(value[key], f"$.payment_reconciliation.{key}", rounded=True)
        for key in ("expected_total_brl", "difference_brl"):
            self.nullable_calculation(value[key], f"$.payment_reconciliation.{key}")
        self.nullable_calculation(value["reconciled"], "$.payment_reconciliation.reconciled", boolean=True)
        self.array(value["payment_types"], "$.payment_reconciliation.payment_types", None, self.string)

    def _no_item_row_rules(self, data: dict[str, Any]) -> None:
        """Enforce the explicit README null/empty-array rule for orders without items."""
        affected = data.get("affected_entities")
        if not isinstance(affected, dict) or affected.get("item_ids") != []:
            return
        def nested(section: str, field: str) -> Any:
            value = data.get(section)
            return value.get(field) if isinstance(value, dict) else None
        for path, value in (
            ("$.payment_reconciliation.expected_total_brl", nested("payment_reconciliation", "expected_total_brl")),
            ("$.payment_reconciliation.difference_brl", nested("payment_reconciliation", "difference_brl")),
            ("$.payment_reconciliation.reconciled", nested("payment_reconciliation", "reconciled")),
        ):
            if value is not None:
                self.error(path, "must be null when the order has no item rows")
        for path, value in (
            ("$.affected_entities.seller_ids", affected.get("seller_ids")),
            ("$.product_context.product_ids", nested("product_context", "product_ids")),
            ("$.product_context.category_names", nested("product_context", "category_names")),
            ("$.delivery_analysis.seller_handoff_analysis", nested("delivery_analysis", "seller_handoff_analysis")),
            ("$.delivery_analysis.late_handoff_seller_ids", nested("delivery_analysis", "late_handoff_seller_ids")),
        ):
            if value != []:
                self.error(path, "must be an empty array when the order has no item rows")

    def _root_cause_analysis(self, value: Any) -> None:
        fields = {"ranked_causes", "responsible_parties"}
        if not self.object(value, "$.root_cause_analysis", fields): return
        def cause(item: Any, path: str) -> None:
            if not self.object(item, path, {"cause_code", "rank"}): return
            self.string(item["cause_code"], f"{path}.cause_code", enum=ROOT_CAUSES)
            if isinstance(item["rank"], bool) or not isinstance(item["rank"], int): self.error(f"{path}.rank", "must be an integer")
        def party(item: Any, path: str) -> None:
            if not self.object(item, path, {"party_type", "party_id"}): return
            self.string(item["party_type"], f"{path}.party_type", enum=PARTY_TYPES)
            self.string(item["party_id"], f"{path}.party_id")
        self.array(value["ranked_causes"], "$.root_cause_analysis.ranked_causes", 3, cause)
        self.array(value["responsible_parties"], "$.root_cause_analysis.responsible_parties", 3, party)

    def _financial_resolution(self, value: Any) -> None:
        if not self.object(value, "$.financial_resolution", {"currency", "recommended_refund_brl"}): return
        self.string(value["currency"], "$.financial_resolution.currency", enum={"BRL"})
        self.number(value["recommended_refund_brl"], "$.financial_resolution.recommended_refund_brl", rounded=True)

    def _resolution_actions(self, value: Any, primary_issue: Any) -> None:
        self.array(value, "$.resolution_actions", 5, lambda item, path: self.string(item, path, enum=set(ACTION_ORDER)))
        if not isinstance(value, list): return
        valid_actions = [item for item in value if item in ACTION_ORDER]
        ranks = [ACTION_ORDER[item] for item in valid_actions]
        if ranks != sorted(ranks): self.error("$.resolution_actions", "must follow README business order")
        if valid_actions and valid_actions[0] not in PRIMARY_ACTIONS:
            self.error("$.resolution_actions[0]", "must be the primary action before supplementary actions")
        if primary_issue == "valid_split_payment" and "verify_payment_allocation" in value:
            self.error("$.resolution_actions", "must not include verify_payment_allocation for valid_split_payment")


def parse_json(path: Path) -> Any:
    def reject_constant(token: str) -> None:
        raise ValueError(f"non-finite JSON value {token!r} is not allowed")
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle, parse_float=Decimal, parse_constant=reject_constant)


def validate_file(path: Path) -> list[ValidationError]:
    errors: list[ValidationError] = []
    if not CASE_FILE_RE.fullmatch(path.name):
        errors.append(ValidationError(str(path), "filename must be EC_001.json through EC_050.json"))
    try:
        data = parse_json(path)
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        return errors + [ValidationError(str(path), f"invalid JSON: {exc}")]
    validator = Validator()
    errors.extend(validator.validate(data))
    if isinstance(data, dict) and isinstance(data.get("case_id"), str) and path.stem != data["case_id"]:
        errors.append(ValidationError(str(path), f"filename does not match case_id {data['case_id']!r}"))
    return errors


def validate_path(path: Path) -> tuple[int, list[ValidationError]]:
    if path.is_file():
        return 1, validate_file(path)
    if not path.is_dir():
        return 0, [ValidationError(str(path), "path does not exist or is neither a file nor directory")]
    files = list(path.iterdir())
    errors: list[ValidationError] = []
    expected = {f"EC_{number:03d}.json" for number in range(1, 51)}
    actual = {entry.name for entry in files if entry.is_file()}
    for entry in files:
        if not entry.is_file() or entry.name not in expected:
            errors.append(ValidationError(str(entry), "unexpected entry; output directory must contain only EC_001.json through EC_050.json"))
    for name in sorted(expected - actual):
        errors.append(ValidationError(str(path / name), "missing required output file"))
    for entry in sorted((item for item in files if item.is_file() and item.name in expected), key=lambda item: item.name):
        errors.extend(validate_file(entry))
    return len(actual & expected), errors


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate K4 EC_POLICY_V2 output JSON files.")
    parser.add_argument("path", type=Path, help="one EC_###.json file or the output directory")
    args = parser.parse_args()
    checked, errors = validate_path(args.path)
    if errors:
        print(f"FAILED: checked {checked} output file(s); found {len(errors)} error(s).")
        for error in errors: print(f"- {error}")
        return 1
    print(f"PASS: checked {checked} output file(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
