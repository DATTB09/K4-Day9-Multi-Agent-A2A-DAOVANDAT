"""Shared base class for deterministic domain agents."""

from __future__ import annotations

from abc import ABC, abstractmethod

from src.data.repository import OlistRepository
from src.domain.handoff import Handoff


class BaseAgent(ABC):
    name: str
    question: str

    def __init__(self, repository: OlistRepository) -> None:
        self.repository = repository

    def missing_order_handoff(self, case_id: str, order_id: str) -> Handoff:
        return Handoff(
            case_id=case_id, from_agent=self.name, to_agent="coordinator_agent", question=self.question,
            missing_facts=[f"order:{order_id} (order_id not found)"],
            recommended_next_step="Stop this domain check; claimed order must be verified.",
            claimed_order_id=order_id,
        )

    @abstractmethod
    def run(self, case_id: str, order_id: str) -> Handoff:
        """Collect only this agent's deterministic domain facts."""
