#!/usr/bin/env python3
"""Inspect an internal EC_POLICY_V2 decision for one input case; writes no submission output."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from src.agents import CustomerAgent, DeliveryAgent, OrderProductAgent, PaymentAgent
from src.agents.policy import PolicyAgent
from src.data.repository import OlistRepository


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect deterministic EC_POLICY_V2 result for EC_###.")
    parser.add_argument("case_id")
    args = parser.parse_args()
    path = Path("input") / f"{args.case_id}.json"
    try: payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"Cannot read {path}: {exc}"); return 1
    order_id = payload.get("customer_request", {}).get("claimed_order_id")
    if not isinstance(order_id, str): print("claimed_order_id is missing or invalid"); return 1
    repository = OlistRepository()
    handoffs = [agent.run(args.case_id, order_id) for agent in [CustomerAgent(repository), OrderProductAgent(repository), PaymentAgent(repository), DeliveryAgent(repository)]]
    print(json.dumps(PolicyAgent().run(args.case_id, order_id, handoffs).to_dict(), ensure_ascii=False, indent=2, allow_nan=False))
    return 0


if __name__ == "__main__": raise SystemExit(main())
