"""Load and normalize all nine Olist CSV files with explicit schemas."""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any

from src.data.normalizers import null_if_blank, parse_decimal, parse_int, parse_timestamp


class DataSchemaError(ValueError):
    pass


CSV_SCHEMAS = {
    "customers": ("olist_customers_dataset.csv", {"customer_id", "customer_unique_id", "customer_zip_code_prefix", "customer_city", "customer_state"}, set(), set(), set()),
    "geolocation": ("olist_geolocation_dataset.csv", {"geolocation_zip_code_prefix", "geolocation_lat", "geolocation_lng", "geolocation_city", "geolocation_state"}, {"geolocation_lat", "geolocation_lng"}, set(), set()),
    "items": ("olist_order_items_dataset.csv", {"order_id", "order_item_id", "product_id", "seller_id", "shipping_limit_date", "price", "freight_value"}, {"price", "freight_value"}, {"order_item_id"}, {"shipping_limit_date"}),
    "payments": ("olist_order_payments_dataset.csv", {"order_id", "payment_sequential", "payment_type", "payment_installments", "payment_value"}, {"payment_value"}, {"payment_sequential", "payment_installments"}, set()),
    "reviews": ("olist_order_reviews_dataset.csv", {"review_id", "order_id", "review_score", "review_comment_title", "review_comment_message", "review_creation_date", "review_answer_timestamp"}, set(), {"review_score"}, {"review_creation_date", "review_answer_timestamp"}),
    "orders": ("olist_orders_dataset.csv", {"order_id", "customer_id", "order_status", "order_purchase_timestamp", "order_approved_at", "order_delivered_carrier_date", "order_delivered_customer_date", "order_estimated_delivery_date"}, set(), set(), {"order_purchase_timestamp", "order_approved_at", "order_delivered_carrier_date", "order_delivered_customer_date", "order_estimated_delivery_date"}),
    "products": ("olist_products_dataset.csv", {"product_id", "product_category_name", "product_name_lenght", "product_description_lenght", "product_photos_qty", "product_weight_g", "product_length_cm", "product_height_cm", "product_width_cm"}, set(), {"product_name_lenght", "product_description_lenght", "product_photos_qty", "product_weight_g", "product_length_cm", "product_height_cm", "product_width_cm"}, set()),
    "sellers": ("olist_sellers_dataset.csv", {"seller_id", "seller_zip_code_prefix", "seller_city", "seller_state"}, set(), set(), set()),
    "category_translation": ("product_category_name_translation.csv", {"product_category_name", "product_category_name_english"}, set(), set(), set()),
}


def default_data_dir() -> Path:
    return Path(__file__).resolve().parents[2] / "data"


def load_csvs(
    data_dir: Path | None = None,
    datasets: set[str] | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """Load and normalize the requested datasets (all of them by default)."""
    data_dir = data_dir or default_data_dir()
    requested = CSV_SCHEMAS.keys() if datasets is None else datasets
    unknown = set(requested) - CSV_SCHEMAS.keys()
    if unknown:
        raise ValueError(f"Unknown Olist dataset(s): {', '.join(sorted(unknown))}")
    loaded: dict[str, list[dict[str, Any]]] = {}
    for dataset, (filename, required, decimal_fields, int_fields, timestamp_fields) in CSV_SCHEMAS.items():
        if dataset not in requested:
            continue
        path = data_dir / filename
        if not path.is_file():
            raise FileNotFoundError(f"Required Olist CSV is missing: {path}")
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            headers = set(reader.fieldnames or [])
            missing = required - headers
            if missing:
                raise DataSchemaError(f"{filename} is missing required columns: {', '.join(sorted(missing))}")
            rows: list[dict[str, Any]] = []
            for row in reader:
                normalized = {key: null_if_blank(value) for key, value in row.items()}
                for field in decimal_fields:
                    normalized[field] = parse_decimal(normalized[field], field=f"{filename}.{field}")
                for field in int_fields:
                    normalized[field] = parse_int(normalized[field], field=f"{filename}.{field}")
                for field in timestamp_fields:
                    normalized[field] = parse_timestamp(normalized[field], field=f"{filename}.{field}")
                rows.append(normalized)
            loaded[dataset] = rows
    return loaded
