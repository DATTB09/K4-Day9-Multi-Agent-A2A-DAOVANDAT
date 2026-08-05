#!/usr/bin/env python3
"""Run the four deterministic fact agents for one input case without writing output."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from src.agents import CustomerAgent, DeliveryAgent, OrderProductAgent, PaymentAgent
from src.data.repository import OlistRepository


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect deterministic domain-agent handoffs for EC_###.")
    parser.add_argument("case_id", help="Input case ID, e.g. EC_001")
    args = parser.parse_args()
    path = Path("input") / f"{args.case_id}.json"
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"Cannot read input case {path}: {exc}")
        return 1
    order_id = payload.get("customer_request", {}).get("claimed_order_id")
    if not isinstance(order_id, str):
        print(f"Input case {path} has no string customer_request.claimed_order_id")
        return 1
    repository = OlistRepository()
    agents = [CustomerAgent(repository), OrderProductAgent(repository), PaymentAgent(repository), DeliveryAgent(repository)]
    print(json.dumps([agent.run(args.case_id, order_id).to_dict() for agent in agents], ensure_ascii=False, indent=2, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
