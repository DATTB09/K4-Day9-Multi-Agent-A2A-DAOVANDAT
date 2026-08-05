"""Policy agent adapter: consumes handoffs and never reads CSV or calls an LLM."""

from __future__ import annotations

from src.domain.handoff import Handoff
from src.policy.ec_policy_v2 import decide
from src.policy.models import PolicyResult


class PolicyAgent:
    name = "policy_agent"

    def run(self, case_id: str, order_id: str, handoffs: list[Handoff]) -> PolicyResult:
        return decide(case_id, order_id, handoffs)
