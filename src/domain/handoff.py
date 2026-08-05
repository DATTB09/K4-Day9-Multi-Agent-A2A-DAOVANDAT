"""JSON-compatible handoff objects shared by domain agents."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from src.data.normalizers import json_safe


@dataclass(frozen=True)
class Fact:
    field: str
    value: Any
    evidence_ids: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {"field": self.field, "value": json_safe(self.value), "evidence_ids": list(self.evidence_ids)}


@dataclass
class Handoff:
    case_id: str
    from_agent: str
    to_agent: str
    question: str
    facts: list[Fact] = field(default_factory=list)
    missing_facts: list[str] = field(default_factory=list)
    conflicts: list[str] = field(default_factory=list)
    recommended_next_step: str = "Send deterministic facts to coordinator agent."
    claimed_order_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "case_id": self.case_id, "from_agent": self.from_agent, "to_agent": self.to_agent,
            "question": self.question, "facts": [fact.to_dict() for fact in self.facts],
            "missing_facts": list(self.missing_facts), "conflicts": list(self.conflicts),
            "recommended_next_step": self.recommended_next_step,
            "claimed_order_id": self.claimed_order_id,
        }
