#!/usr/bin/env python3
"""Run the deterministic EC_POLICY_V2 pipeline for all 50 supplied cases."""

from __future__ import annotations

import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from src.agents.coordinator import CoordinatorAgent, PipelineBlockedError
from src.agents.verifier import VerifierAgent
from src.domain.output_builder import build_output


ROOT = Path(__file__).resolve().parent
TRACE_PATH = ROOT / "logging" / "trace.jsonl"


class BatchTracer:
    def __init__(self) -> None:
        TRACE_PATH.write_text("", encoding="utf-8")

    def write(self, event: str, case_id: str, **details) -> None:
        record = {
            "timestamp": datetime.now(timezone.utc).isoformat(), "case_id": case_id, "event": event,
            "decision_mode": "deterministic", "llm_used_for_decision": False, **details,
        }
        with TRACE_PATH.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False, allow_nan=False) + "\n")


def load_case(case_id: str) -> dict:
    path = ROOT / "input" / f"{case_id}.json"
    return json.loads(path.read_text(encoding="utf-8"))


def main() -> int:
    tracer = BatchTracer()
    coordinator = CoordinatorAgent()
    verifier = VerifierAgent(coordinator.repository)
    built: dict[str, dict] = {}
    failures: dict[str, list[str]] = {}
    distribution: Counter[str] = Counter()
    for number in range(1, 51):
        case_id = f"EC_{number:03d}"
        try:
            case = load_case(case_id); tracer.write("input_accepted", case_id)
            tracer.write("coordinator_dispatch", case_id, agents=["customer_agent", "order_product_agent", "payment_agent", "delivery_agent"])
            result = coordinator.run(case)
            for handoff in result.handoffs: tracer.write("agent_handoff", case_id, from_agent=handoff.from_agent)
            tracer.write("policy_decision", case_id, matched_rule=result.policy_result.matched_rule)
            output = build_output(case, result.handoffs, result.policy_result); tracer.write("output_built", case_id)
            verified = verifier.verify(case, output, result.handoffs, result.policy_result, decision_mode=result.decision_mode, llm_used_for_decision=result.llm_used_for_decision)
            tracer.write("verifier_result", case_id, passed=verified.passed, errors=verified.errors)
            if not verified.passed:
                failures[case_id] = verified.errors; tracer.write("output_blocked", case_id, reason="verifier_failed"); continue
            built[case_id] = output; distribution[output["case_assessment"]["primary_issue"]] += 1
        except (OSError, json.JSONDecodeError, PipelineBlockedError, ValueError) as exc:
            failures[case_id] = [str(exc)]; tracer.write("output_blocked", case_id, reason=str(exc))
    if failures:
        print(json.dumps({"passed": len(built), "failed": len(failures), "failures": failures, "primary_issue_distribution": distribution}, ensure_ascii=False, indent=2))
        return 1
    output_dir = ROOT / "output"
    unexpected = [entry.name for entry in output_dir.iterdir() if entry.name not in {f"EC_{number:03d}.json" for number in range(1, 51)}]
    if unexpected:
        print(json.dumps({"passed": 0, "failed": 50, "failures": {"output_directory": [f"unexpected existing entries: {unexpected}"]}}, ensure_ascii=False, indent=2))
        return 1
    for case_id, output in built.items():
        with (output_dir / f"{case_id}.json").open("w", encoding="utf-8") as handle:
            json.dump(output, handle, ensure_ascii=False, indent=2, allow_nan=False); handle.write("\n")
        tracer.write("output_written", case_id, output_file=f"output/{case_id}.json")
    print(json.dumps({"passed": len(built), "failed": 0, "primary_issue_distribution": distribution}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
