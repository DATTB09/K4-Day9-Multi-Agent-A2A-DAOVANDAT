#!/usr/bin/env python3
"""Print normalized deterministic facts for one Olist order; never creates submission output."""

from __future__ import annotations

import argparse
import json

from src.data.normalizers import json_safe
from src.data.repository import OlistRepository, calculate_expected_total, calculate_freight_total, calculate_item_total, calculate_payment_difference, calculate_payment_total, is_payment_reconciled


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect normalized Olist facts for an order.")
    parser.add_argument("order_id")
    args = parser.parse_args()
    repository = OlistRepository()
    context = repository.get_complete_order_context(args.order_id)
    if context is None:
        print(f"Order not found: {args.order_id}")
        return 1
    items, payments = context["items"], context["payments"]
    context["payment_facts"] = {
        "item_total_brl": calculate_item_total(items), "freight_total_brl": calculate_freight_total(items),
        "expected_total_brl": calculate_expected_total(items), "payment_total_brl": calculate_payment_total(payments),
        "difference_brl": calculate_payment_difference(items, payments), "reconciled": is_payment_reconciled(items, payments),
    }
    print(json.dumps(json_safe(context), indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
