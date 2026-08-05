#!/usr/bin/env python3
"""Run one deterministic case and write output only after verification passes."""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from src.agents.coordinator import CoordinatorAgent, PipelineBlockedError
from src.agents.verifier import VerifierAgent
from src.domain.output_builder import build_output
from src.llm_assist import verifier_warnings


ROOT = Path(__file__).resolve().parent


def trace(event: str, case_id: str, **details) -> None:
    record = {"timestamp": datetime.now(timezone.utc).isoformat(), "case_id": case_id, "event": event, "decision_mode": "deterministic", "llm_used_for_decision": False, **details}
    with (ROOT / "logging" / "trace.jsonl").open("a", encoding="utf-8") as handle: handle.write(json.dumps(record, ensure_ascii=False, allow_nan=False) + "\n")


def main() -> int:
    parser = argparse.ArgumentParser(description="Run one deterministic K4 EC_POLICY_V2 case.")
    parser.add_argument("case_id")
    args = parser.parse_args()
    input_path = ROOT / "input" / f"{args.case_id}.json"
    try: case = json.loads(input_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc: print(f"Cannot read input: {exc}"); return 1
    trace("input_accepted", args.case_id)
    try:
        coordinator = CoordinatorAgent(); trace("coordinator_dispatch", args.case_id, agents=["customer_agent", "order_product_agent", "payment_agent", "delivery_agent"])
        result = coordinator.run(case)
        for assist in result.llm_assists or []: trace("llm_call", args.case_id, prompt_role=assist.role, response_status=assist.status, error=assist.error, llm_used_for_coordination=assist.status == "ok")
        for handoff in result.handoffs: trace("agent_handoff", args.case_id, from_agent=handoff.from_agent)
        trace("policy_decision", args.case_id, matched_rule=result.policy_result.matched_rule)
        output = build_output(case, result.handoffs, result.policy_result); trace("output_built", args.case_id)
        assist = verifier_warnings(output, output["evidence_ids"])
        trace("llm_call", args.case_id, prompt_role=assist.role, response_status=assist.status, error=assist.error, llm_used_for_coordination=assist.status == "ok")
        verification = VerifierAgent(coordinator.repository).verify(case, output, result.handoffs, result.policy_result, decision_mode=result.decision_mode, llm_used_for_decision=result.llm_used_for_decision)
    except PipelineBlockedError as exc: trace("output_blocked", args.case_id, reason=str(exc)); print(f"BLOCKED: {exc}"); return 1
    trace("verifier_result", args.case_id, passed=verification.passed, errors=verification.errors)
    if not verification.passed: trace("output_blocked", args.case_id, reason="verifier_failed"); print(json.dumps(verification.to_dict(), indent=2)); return 1
    output_path = ROOT / "output" / f"{args.case_id}.json"
    (ROOT / "output" / ".gitkeep").unlink(missing_ok=True)
    with output_path.open("w", encoding="utf-8") as handle: json.dump(output, handle, ensure_ascii=False, indent=2, allow_nan=False); handle.write("\n")
    trace("output_written", args.case_id, output_file=str(output_path.relative_to(ROOT)))
    print(json.dumps(verification.to_dict(), indent=2)); return 0


if __name__ == "__main__": raise SystemExit(main())
