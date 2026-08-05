"""Independent deterministic verification for a single candidate output."""

from __future__ import annotations

import json
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from check_environment import metadata_matches_source, read_metadata
from src.data.repository import OlistRepository, calculate_delivery_variance_hours, calculate_expected_total, calculate_freight_total, calculate_handoff_variance_hours, calculate_item_total, calculate_payment_difference, calculate_payment_total, is_payment_reconciled
from src.domain.handoff import Handoff
from src.policy.ec_policy_v2 import decide
from src.policy.models import PolicyResult
from validate_outputs import validate_file


@dataclass
class VerificationResult:
    case_id: str
    passed: bool
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]: return {"case_id": self.case_id, "passed": self.passed, "errors": self.errors, "warnings": self.warnings}


def _facts(handoffs: list[Handoff]) -> dict[str, Any]:
    return {fact.field: fact.value for handoff in handoffs for fact in handoff.facts}


class VerifierAgent:
    name = "verifier_agent"

    def __init__(self, repository: OlistRepository, metadata_path: Path | None = None) -> None:
        self.repository = repository
        self.metadata_path = metadata_path

    def verify(self, case: dict[str, Any], output: dict[str, Any], handoffs: list[Handoff], policy_result: PolicyResult, *, decision_mode: str, llm_used_for_decision: bool) -> VerificationResult:
        errors: list[str] = []; case_id = case.get("case_id", "<missing>")
        if case.get("policy_version") != "EC_POLICY_V2": errors.append("input policy_version is not EC_POLICY_V2")
        if decision_mode != "deterministic" or llm_used_for_decision: errors.append("LLM is not allowed in the decision path")
        try:
            metadata = read_metadata(self.metadata_path) if self.metadata_path else read_metadata()
            if not metadata_matches_source(metadata): errors.append("metadata model does not match source configuration")
        except Exception as exc: errors.append(f"metadata validation failed: {exc}")
        try: json.dumps(output, allow_nan=False)
        except (TypeError, ValueError) as exc: errors.append(f"output is not JSON-safe: {exc}")
        with tempfile.TemporaryDirectory() as directory:
            candidate = Path(directory) / f"{case_id}.json"
            candidate.write_text(json.dumps(output, allow_nan=False), encoding="utf-8")
            errors.extend(str(error) for error in validate_file(candidate))
        if output.get("case_id") != case_id: errors.append("output case_id does not match input")
        order_id = case.get("customer_request", {}).get("claimed_order_id")
        if output.get("affected_entities", {}).get("order_ids") != [order_id]: errors.append("affected order_ids must contain only claimed order")
        if any(order == order_id for order in output.get("customer_context", {}).get("related_order_ids", [])): errors.append("claimed order appears in related_order_ids")
        order = self.repository.get_order(order_id)
        if order is None: errors.append("claimed order does not exist in CSV"); return VerificationResult(case_id, False, errors)
        self._verify_evidence(output, order_id, errors)
        self._verify_entities(output, order_id, errors)
        self._verify_calculations(output, order_id, errors)
        self._verify_policy(output, case_id, order_id, handoffs, policy_result, errors)
        return VerificationResult(case_id, not errors, errors)

    def _verify_evidence(self, output: dict[str, Any], order_id: str, errors: list[str]) -> None:
        causes = [cause.get("cause_code") for cause in output["root_cause_analysis"]["ranked_causes"]]
        for evidence in output["evidence_ids"]:
            parts = evidence.split(":")
            if len(parts) < 2: errors.append(f"malformed evidence: {evidence}"); continue
            if parts[0] == "order" and self.repository.get_order(parts[1]) is None: errors.append(f"unknown order evidence: {evidence}")
            elif parts[0] == "item" and (len(parts) != 3 or not any(str(item["order_item_id"]) == parts[2] for item in self.repository.get_order_items(parts[1]))): errors.append(f"unknown item evidence: {evidence}")
            elif parts[0] == "payment" and (len(parts) != 3 or not any(str(payment["payment_sequential"]) == parts[2] for payment in self.repository.get_order_payments(parts[1]))): errors.append(f"unknown payment evidence: {evidence}")
            elif parts[0] == "seller" and self.repository.get_seller(parts[1]) is None: errors.append(f"unknown seller evidence: {evidence}")
            elif parts[0] == "policy" and parts[1] not in causes: errors.append(f"policy evidence does not match root cause: {evidence}")

    def _verify_entities(self, output: dict[str, Any], order_id: str, errors: list[str]) -> None:
        items = self.repository.get_order_items(order_id)
        valid_items = {f"{order_id}:{item['order_item_id']}" for item in items}; valid_sellers = {item["seller_id"] for item in items}; valid_products = {item["product_id"] for item in items}; valid_payments = {f"{order_id}:{payment['payment_sequential']}" for payment in self.repository.get_order_payments(order_id)}
        for field, valid in (("item_ids", valid_items), ("seller_ids", valid_sellers), ("payment_ids", valid_payments)):
            if not set(output["affected_entities"][field]) <= valid: errors.append(f"affected_entities.{field} contains unknown source entity")
        if not set(output["product_context"]["product_ids"]) <= valid_products: errors.append("product_context contains unknown product")
        for party in output["root_cause_analysis"]["responsible_parties"]:
            if party["party_type"] == "seller" and party["party_id"] not in valid_sellers: errors.append("responsible seller is not on order")
            if party["party_type"] == "seller" and f"seller:{party['party_id']}" not in output["evidence_ids"]: errors.append("responsible seller lacks evidence")

    def _verify_calculations(self, output: dict[str, Any], order_id: str, errors: list[str]) -> None:
        items, payments = self.repository.get_order_items(order_id), self.repository.get_order_payments(order_id)
        payment = output["payment_reconciliation"]
        expected = {"item_total_brl": calculate_item_total(items), "freight_total_brl": calculate_freight_total(items), "expected_total_brl": calculate_expected_total(items), "payment_total_brl": calculate_payment_total(payments), "difference_brl": calculate_payment_difference(items, payments), "reconciled": is_payment_reconciled(items, payments)}
        for key, value in expected.items():
            if payment.get(key) != value: errors.append(f"payment calculation mismatch: {key}")
        delivery = output["delivery_analysis"]
        if delivery.get("delivery_variance_hours") != calculate_delivery_variance_hours(self.repository.get_order(order_id)): errors.append("delivery variance mismatch")
        for analysis in delivery.get("seller_handoff_analysis", []):
            seller_items = [item for item in items if item["seller_id"] == analysis["seller_id"]]
            if not seller_items: errors.append("handoff seller is not on order"); continue
            item = min(seller_items, key=lambda row: (row["shipping_limit_date"] is None, row["shipping_limit_date"]))
            if analysis.get("handoff_variance_hours") != calculate_handoff_variance_hours(self.repository.get_order(order_id), item): errors.append("handoff variance mismatch")
        refund = output["financial_resolution"]["recommended_refund_brl"]
        if refund != 0 and refund not in {expected["payment_total_brl"], expected["freight_total_brl"]}: errors.append("refund does not match policy-eligible source total")

    def _verify_policy(self, output: dict[str, Any], case_id: str, order_id: str, handoffs: list[Handoff], policy_result: PolicyResult, errors: list[str]) -> None:
        expected = decide(case_id, order_id, handoffs)
        if expected.decision_status != "decided": errors.append("policy facts are insufficient") ; return
        assessment = output["case_assessment"]
        if assessment["primary_issue"] != expected.primary_issue: errors.append("primary issue does not match rule priority")
        if assessment["secondary_issues"] != expected.secondary_issues: errors.append("secondary issues do not match policy facts/order")
        if output["root_cause_analysis"] != {"ranked_causes": expected.ranked_causes, "responsible_parties": expected.responsible_parties}: errors.append("root cause or responsible parties do not match policy")
        if output["financial_resolution"]["recommended_refund_brl"] != expected.recommended_refund_brl: errors.append("refund does not match policy")
        if output["resolution_actions"] != expected.resolution_actions: errors.append("actions do not match policy")
        if assessment["case_status"] != expected.case_status: errors.append("case_status does not match refund/policy")
