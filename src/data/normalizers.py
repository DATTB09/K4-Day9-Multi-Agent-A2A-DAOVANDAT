"""Safe, standard-library-only CSV value normalization."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any


TIMESTAMP_FORMAT = "%Y-%m-%d %H:%M:%S"


def null_if_blank(value: str | None) -> str | None:
    if value is None or value == "":
        return None
    return value


def parse_decimal(value: str | None, *, field: str) -> Decimal | None:
    value = null_if_blank(value)
    if value is None:
        return None
    try:
        return Decimal(value)
    except InvalidOperation as exc:
        raise ValueError(f"Invalid decimal in {field}: {value!r}") from exc


def parse_int(value: str | None, *, field: str) -> int | None:
    decimal = parse_decimal(value, field=field)
    if decimal is None:
        return None
    if decimal != decimal.to_integral_value():
        raise ValueError(f"Invalid integer in {field}: {value!r}")
    return int(decimal)


def parse_timestamp(value: str | None, *, field: str) -> datetime | None:
    value = null_if_blank(value)
    if value is None:
        return None
    try:
        return datetime.strptime(value, TIMESTAMP_FORMAT)
    except ValueError as exc:
        raise ValueError(f"Invalid timestamp in {field}: {value!r}") from exc


def round_business(value: Decimal | None) -> float | None:
    if value is None:
        return None
    return float(value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def json_safe(value: Any) -> Any:
    """Convert standard Python fact objects to JSON-safe primitives, never NaN/NaT."""
    if value is None or isinstance(value, (str, bool, int, float)):
        return value
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, datetime):
        return value.strftime(TIMESTAMP_FORMAT)
    if isinstance(value, list):
        return [json_safe(item) for item in value]
    if isinstance(value, dict):
        return {key: json_safe(item) for key, item in value.items()}
    raise TypeError(f"Unsupported fact value type: {type(value).__name__}")
