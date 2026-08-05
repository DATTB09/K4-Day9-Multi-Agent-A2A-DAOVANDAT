"""Non-authoritative Ollama assistance: fixed JSON schemas, never decision inputs."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from src.llm_client import OllamaError, OllamaUnavailableError, chat


@dataclass
class AssistResult:
    role: str
    status: str
    data: dict[str, Any] | None = None
    error: str | None = None


SCHEMAS = {
    "coordination_plan": {"questions": list},
    "handoff_summary": {"summary": str, "fact_fields": list},
    "verifier_warnings": {"warnings": list, "suspected_conflicts": list},
}
_UNAVAILABLE_ERROR: str | None = None


def _validate(role: str, data: Any) -> dict[str, Any]:
    schema = SCHEMAS[role]
    if not isinstance(data, dict) or set(data) != set(schema): raise ValueError("response fields do not match fixed schema")
    for key, expected_type in schema.items():
        if not isinstance(data[key], expected_type): raise ValueError(f"{key} has invalid type")
        if expected_type is list and not all(isinstance(item, str) for item in data[key]): raise ValueError(f"{key} must contain strings")
    return data


def request(role: str, payload: dict[str, Any]) -> AssistResult:
    """Call qwen2.5:7b for an advisory-only JSON response; failures are contained."""
    global _UNAVAILABLE_ERROR
    if role not in SCHEMAS: return AssistResult(role, "error", error="unknown role")
    if _UNAVAILABLE_ERROR is not None:
        return AssistResult(role, "error", error=f"Ollama unavailable (cached): {_UNAVAILABLE_ERROR}")
    prompt = (
        "Return JSON only. You are advisory and cannot decide policy, refund, evidence, actions, or output fields. "
        f"Role: {role}. Required exact JSON keys/types: { {key: value.__name__ for key, value in SCHEMAS[role].items()} }. "
        f"Input: {json.dumps(payload, ensure_ascii=False, default=str)}"
    )
    try:
        response = chat([{"role": "system", "content": "Return only valid JSON matching the requested schema."}, {"role": "user", "content": prompt}], timeout=5)
        content = response["message"]["content"]
        return AssistResult(role, "ok", data=_validate(role, json.loads(content)))
    except (OllamaUnavailableError, TimeoutError) as exc:
        _UNAVAILABLE_ERROR = str(exc)
        return AssistResult(role, "error", error=str(exc))
    except (OllamaError, KeyError, TypeError, json.JSONDecodeError, ValueError) as exc:
        return AssistResult(role, "error", error=str(exc))


def coordination_plan(case: dict[str, Any]) -> AssistResult:
    request_data = case.get("customer_request", {})
    return request("coordination_plan", {"ticket_text": request_data.get("message"), "language": request_data.get("language")})


def handoff_summary(handoff_fields: list[str]) -> AssistResult:
    return request("handoff_summary", {"fact_fields": handoff_fields})


def verifier_warnings(output: dict[str, Any], evidence_ids: list[str]) -> AssistResult:
    return request("verifier_warnings", {"output": output, "evidence_ids": evidence_ids})
