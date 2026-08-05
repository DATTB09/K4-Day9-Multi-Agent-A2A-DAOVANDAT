"""Declarative, fail-closed EC_POLICY_V2 rule engine."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Callable

from src.domain.handoff import Handoff
from src.policy.models import PolicyResult


EXPECTED_AGENTS = {"customer_agent", "order_product_agent", "payment_agent", "delivery_agent"}
SECONDARY_ORDER = ("multi_item_order", "multi_seller_order", "split_payment", "repeat_customer", "multiple_categories")


def _unique(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value not in seen:
            seen.add(value)
            result.append(value)
    return result


def _money(value: Any) -> float | None:
    if value is None or isinstance(value, bool): return None
    try: money = Decimal(str(value))
    except (InvalidOperation, ValueError): return None
    if not money.is_finite() or money < 0: return None
    return float(money.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


@dataclass(frozen=True)
class RuleDecision:
    primary_issue: str
    root_cause: str
    responsible_parties: list[dict[str, str]]
    refund_brl: float
    main_action: str


@dataclass(frozen=True)
class PolicyRule:
    """One independent declarative policy rule, ordered solely by priority."""
    name: str
    priority: int
    required_facts: tuple[str, ...]
    applicable: Callable[[dict[str, Any]], bool]
    predicate: Callable[[dict[str, Any]], bool]
    decision_builder: Callable[[dict[str, Any], list[str]], RuleDecision | None]

    def missing_required_facts(self, facts: dict[str, Any]) -> list[str]:
        return [field for field in self.required_facts if facts.get(field) is None]

    def matches(self, facts: dict[str, Any]) -> bool:
        return not self.missing_required_facts(facts) and self.predicate(facts)


def _collect(case_id: str, order_id: str, handoffs: list[Handoff]) -> tuple[dict[str, Any], list[str], list[str], list[str]]:
    facts: dict[str, Any] = {}
    missing: list[str] = []
    conflicts: list[str] = []
    evidence: list[str] = []
    names = {handoff.from_agent for handoff in handoffs}
    missing.extend(f"handoff:{name}" for name in sorted(EXPECTED_AGENTS - names))
    for handoff in handoffs:
        if handoff.case_id != case_id: conflicts.append(f"case_id mismatch from {handoff.from_agent}: {handoff.case_id}")
        if handoff.claimed_order_id != order_id: conflicts.append(f"claimed order mismatch from {handoff.from_agent}: {handoff.claimed_order_id}")
        missing.extend(handoff.missing_facts); conflicts.extend(handoff.conflicts)
        for fact in handoff.facts:
            if fact.field in facts and facts[fact.field] != fact.value: conflicts.append(f"conflicting fact value: {fact.field}")
            else: facts[fact.field] = fact.value
            evidence.extend(fact.evidence_ids)
    evidence = _unique(evidence)
    if evidence and f"order:{order_id}" not in evidence: conflicts.append(f"claimed order evidence missing: order:{order_id}")
    return facts, _unique(missing), _unique(conflicts), evidence


def _platform_decision(primary: str, cause: str) -> Callable[[dict[str, Any], list[str]], RuleDecision]:
    return lambda facts, evidence: RuleDecision(primary, cause, [{"party_type": "platform", "party_id": "OLIST_PLATFORM"}], _money(facts["payment_total_brl"]) or 0.0, "issue_full_refund")


def _seller_decision(facts: dict[str, Any], evidence: list[str]) -> RuleDecision | None:
    late_sellers = _unique(list(facts["late_handoff_seller_ids"]))
    if any(f"seller:{seller_id}" not in evidence for seller_id in late_sellers): return None
    return RuleDecision("late_delivery_seller", "SELLER_HANDOFF_AFTER_LIMIT", [{"party_type": "seller", "party_id": seller_id} for seller_id in late_sellers], _money(facts["freight_total_brl"]) or 0.0, "refund_freight")


def _logistics_decision(facts: dict[str, Any], evidence: list[str]) -> RuleDecision:
    return RuleDecision("late_delivery_logistics", "CARRIER_DELIVERED_AFTER_ESTIMATE", [{"party_type": "logistics_provider", "party_id": "LOGISTICS_PROVIDER"}], _money(facts["freight_total_brl"]) or 0.0, "refund_freight")


def _split_decision(facts: dict[str, Any], evidence: list[str]) -> RuleDecision:
    return RuleDecision("valid_split_payment", "MULTIPLE_PAYMENTS_RECONCILED", [], 0.0, "explain_valid_split_payment")


def _unsupported_decision(facts: dict[str, Any], evidence: list[str]) -> RuleDecision:
    return RuleDecision("unsupported_late_claim", "DELIVERY_WITHIN_ESTIMATE", [], 0.0, "reject_late_refund")


RULES: tuple[PolicyRule, ...] = (
    PolicyRule("canceled_order_paid", 1, ("order_status", "payment_total_brl"), lambda f: f.get("order_status") == "canceled", lambda f: _money(f["payment_total_brl"]) is not None and _money(f["payment_total_brl"]) > 0, _platform_decision("canceled_order_paid", "ORDER_CANCELED_AFTER_PAYMENT")),
    PolicyRule("unavailable_order_paid", 2, ("order_status", "payment_total_brl"), lambda f: f.get("order_status") == "unavailable", lambda f: _money(f["payment_total_brl"]) is not None and _money(f["payment_total_brl"]) > 0, _platform_decision("unavailable_order_paid", "ORDER_UNAVAILABLE_AFTER_PAYMENT")),
    PolicyRule("late_delivery_seller", 3, ("delivery_late", "seller_handoff_late", "late_handoff_seller_ids", "freight_total_brl"), lambda f: f.get("delivery_late") is True, lambda f: bool(f["late_handoff_seller_ids"]) and f["seller_handoff_late"] is True and _money(f["freight_total_brl"]) is not None, _seller_decision),
    PolicyRule("late_delivery_logistics", 4, ("delivery_late", "seller_handoff_late", "late_handoff_seller_ids", "freight_total_brl"), lambda f: f.get("delivery_late") is True, lambda f: not f["late_handoff_seller_ids"] and f["seller_handoff_late"] is False and _money(f["freight_total_brl"]) is not None, _logistics_decision),
    PolicyRule("valid_split_payment", 5, ("payment_count", "reconciled"), lambda f: f.get("reconciled") is True, lambda f: f["payment_count"] >= 2 and f["reconciled"] is True, _split_decision),
    PolicyRule("unsupported_late_claim", 6, ("delivery_late", "reconciled"), lambda f: f.get("delivery_late") is False, lambda f: f["delivery_late"] is False and f["reconciled"] is True, _unsupported_decision),
)


def _secondary(facts: dict[str, Any]) -> list[str]:
    return [issue for issue in SECONDARY_ORDER if facts.get(issue) is True]


def _result(case_id: str, decision: RuleDecision, facts: dict[str, Any], missing: list[str], conflicts: list[str], source_evidence: list[str]) -> PolicyResult:
    policy_evidence = [f"policy:{decision.root_cause}"]
    return PolicyResult(
        case_id, "decided", decision.primary_issue, decision.primary_issue, _secondary(facts),
        "action_required" if decision.refund_brl > 0 else "no_action", 1.0 if not missing else 0.9,
        [{"cause_code": decision.root_cause, "rank": 1}], decision.responsible_parties, decision.refund_brl,
        [decision.main_action], source_evidence, policy_evidence, _unique(source_evidence + policy_evidence), missing, conflicts,
    )


def _insufficient(case_id: str, missing: list[str], conflicts: list[str], evidence: list[str]) -> PolicyResult:
    return PolicyResult(case_id, "insufficient_facts", source_evidence_ids=evidence, evidence_ids=evidence, missing_facts=_unique(missing), conflicts=_unique(conflicts))


def decide(case_id: str, order_id: str, handoffs: list[Handoff]) -> PolicyResult:
    """Choose the first matching declarative rule by priority; never infer missing facts."""
    facts, missing, conflicts, evidence = _collect(case_id, order_id, handoffs)
    if conflicts: return _insufficient(case_id, missing, conflicts, evidence)
    if any(field.startswith("handoff:") for field in missing):
        return _insufficient(case_id, missing, conflicts, evidence)
    for rule in sorted(RULES, key=lambda item: item.priority):
        if not rule.applicable(facts):
            continue
        absent = rule.missing_required_facts(facts)
        if absent:
            return _insufficient(case_id, missing + absent, conflicts, evidence)
        if not rule.matches(facts):
            continue
        decision = rule.decision_builder(facts, evidence)
        if decision is None:
            return _insufficient(case_id, missing + ["seller evidence for late handoff"], conflicts, evidence)
        return _result(case_id, decision, facts, missing, conflicts, evidence)
    return _insufficient(case_id, missing + ["facts matching an EC_POLICY_V2 primary rule"], conflicts, evidence)
