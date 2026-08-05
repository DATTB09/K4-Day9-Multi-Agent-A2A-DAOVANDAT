"""JSON-safe internal policy decision model; this is not the final submission schema."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class PolicyResult:
    case_id: str
    decision_status: str
    matched_rule: str | None = None
    primary_issue: str | None = None
    secondary_issues: list[str] = field(default_factory=list)
    case_status: str | None = None
    confidence: float | None = None
    ranked_causes: list[dict[str, Any]] = field(default_factory=list)
    responsible_parties: list[dict[str, str]] = field(default_factory=list)
    recommended_refund_brl: float | None = None
    resolution_actions: list[str] = field(default_factory=list)
    source_evidence_ids: list[str] = field(default_factory=list)
    policy_evidence_ids: list[str] = field(default_factory=list)
    evidence_ids: list[str] = field(default_factory=list)
    missing_facts: list[str] = field(default_factory=list)
    conflicts: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "case_id": self.case_id, "decision_status": self.decision_status,
            "matched_rule": self.matched_rule, "primary_issue": self.primary_issue,
            "secondary_issues": list(self.secondary_issues), "case_status": self.case_status,
            "confidence": self.confidence, "ranked_causes": list(self.ranked_causes),
            "responsible_parties": list(self.responsible_parties), "recommended_refund_brl": self.recommended_refund_brl,
            "resolution_actions": list(self.resolution_actions), "source_evidence_ids": list(self.source_evidence_ids),
            "policy_evidence_ids": list(self.policy_evidence_ids), "evidence_ids": list(self.evidence_ids),
            "missing_facts": list(self.missing_facts), "conflicts": list(self.conflicts),
        }
