"""The single deterministic builder for the 11-field submission object."""

from __future__ import annotations

from typing import Any

from src.data.normalizers import json_safe
from src.domain.handoff import Handoff
from src.policy.models import PolicyResult


LIMITS = {"order_ids": 5, "item_ids": 5, "seller_ids": 3, "payment_ids": 5, "related_order_ids": 5, "product_ids": 5, "category_names": 5, "ranked_causes": 3, "responsible_parties": 3, "evidence_ids": 20, "resolution_actions": 5}


def _facts(handoffs: list[Handoff]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for handoff in handoffs:
        for fact in handoff.facts:
            result[fact.field] = json_safe(fact.value)
    return result


def _unique(values: list[str]) -> list[str]:
    seen: set[str] = set(); result: list[str] = []
    for value in values:
        if value not in seen: seen.add(value); result.append(value)
    return result


def build_output(case: dict[str, Any], handoffs: list[Handoff], policy_result: PolicyResult) -> dict[str, Any]:
    """Build exactly the README output schema; callers must verify before writing."""
    if policy_result.decision_status != "decided":
        raise ValueError("Cannot build submission output from an insufficient policy result")
    order_id = case["customer_request"]["claimed_order_id"]
    facts = _facts(handoffs)
    # Output schema requires late_handoff to be boolean. Unknown timing remains in domain missing_facts;
    # it is deliberately omitted here rather than being guessed as false.
    seller_analysis = [analysis for analysis in facts.get("seller_handoff_analysis", []) if analysis.get("late_handoff") is not None][:LIMITS["seller_ids"]]
    evidence = _unique(policy_result.evidence_ids)[:LIMITS["evidence_ids"]]
    return {
        "case_id": case["case_id"],
        "case_assessment": {"primary_issue": policy_result.primary_issue, "secondary_issues": policy_result.secondary_issues, "case_status": policy_result.case_status, "confidence": policy_result.confidence},
        "affected_entities": {"order_ids": [order_id], "item_ids": facts.get("item_ids", [])[:LIMITS["item_ids"]], "seller_ids": facts.get("seller_ids", [])[:LIMITS["seller_ids"]], "payment_ids": facts.get("payment_ids", [])[:LIMITS["payment_ids"]]},
        "customer_context": {"customer_unique_id": facts.get("customer_unique_id"), "related_order_ids": facts.get("related_order_ids", [])[:LIMITS["related_order_ids"]]},
        "product_context": {"product_ids": facts.get("product_ids", [])[:LIMITS["product_ids"]], "category_names": facts.get("category_names", [])[:LIMITS["category_names"]]},
        "delivery_analysis": {"delivered_at": facts.get("delivered_at"), "estimated_delivery_at": facts.get("estimated_delivery_at"), "carrier_handoff_at": facts.get("carrier_handoff_at"), "delivery_variance_hours": facts.get("delivery_variance_hours"), "seller_handoff_analysis": seller_analysis, "late_handoff_seller_ids": facts.get("late_handoff_seller_ids", [])[:LIMITS["seller_ids"]]},
        "payment_reconciliation": {"currency": "BRL", "item_total_brl": facts.get("item_total_brl"), "freight_total_brl": facts.get("freight_total_brl"), "expected_total_brl": facts.get("expected_total_brl"), "payment_total_brl": facts.get("payment_total_brl"), "difference_brl": facts.get("difference_brl"), "reconciled": facts.get("reconciled"), "payment_types": facts.get("payment_types", [])},
        "root_cause_analysis": {"ranked_causes": policy_result.ranked_causes[:LIMITS["ranked_causes"]], "responsible_parties": policy_result.responsible_parties[:LIMITS["responsible_parties"]]},
        "evidence_ids": evidence,
        "financial_resolution": {"currency": "BRL", "recommended_refund_brl": policy_result.recommended_refund_brl},
        "resolution_actions": policy_result.resolution_actions[:LIMITS["resolution_actions"]],
    }
