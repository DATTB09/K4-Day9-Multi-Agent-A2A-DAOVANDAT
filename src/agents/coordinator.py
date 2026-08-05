"""Fixed deterministic coordinator; it does not decide policy or invoke an LLM."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from src.agents import CustomerAgent, DeliveryAgent, OrderProductAgent, PaymentAgent
from src.agents.policy import PolicyAgent
from src.data.repository import OlistRepository
from src.domain.handoff import Handoff
from src.llm_assist import coordination_plan, handoff_summary, AssistResult
from src.policy.models import PolicyResult


class PipelineBlockedError(ValueError): pass


@dataclass
class CoordinationResult:
    case: dict[str, Any]
    handoffs: list[Handoff]
    policy_result: PolicyResult
    decision_mode: str = "deterministic"
    llm_used_for_decision: bool = False
    llm_assists: list[AssistResult] = None


class CoordinatorAgent:
    name = "coordinator_agent"

    def __init__(self, repository: OlistRepository | None = None) -> None:
        self.repository = repository or OlistRepository()

    def run(self, case: dict[str, Any]) -> CoordinationResult:
        try:
            case_id = case["case_id"]
            order_id = case["customer_request"]["claimed_order_id"]
            policy_version = case["policy_version"]
        except (KeyError, TypeError) as exc:
            raise PipelineBlockedError(f"Invalid input case structure: {exc}") from exc
        if not isinstance(case_id, str) or not isinstance(order_id, str): raise PipelineBlockedError("case_id and claimed_order_id must be strings")
        if policy_version != "EC_POLICY_V2": raise PipelineBlockedError("Only EC_POLICY_V2 is accepted")
        assists = [coordination_plan(case)]
        agents = [CustomerAgent(self.repository), OrderProductAgent(self.repository), PaymentAgent(self.repository), DeliveryAgent(self.repository)]
        handoffs = [agent.run(case_id, order_id) for agent in agents]
        if any(handoff.case_id != case_id or handoff.claimed_order_id != order_id for handoff in handoffs):
            raise PipelineBlockedError("Domain handoff case_id or claimed_order_id mismatch")
        policy_result = PolicyAgent().run(case_id, order_id, handoffs)
        if policy_result.decision_status != "decided":
            raise PipelineBlockedError(f"Policy blocked: {', '.join(policy_result.missing_facts or policy_result.conflicts)}")
        assists.append(handoff_summary([fact.field for handoff in handoffs for fact in handoff.facts]))
        return CoordinationResult(case, handoffs, policy_result, llm_assists=assists)
