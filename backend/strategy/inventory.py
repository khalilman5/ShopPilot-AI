
"""Inventory management for ShopPilot AI."""

from __future__ import annotations

from dataclasses import dataclass, replace
from math import isfinite
from typing import Iterable, Mapping

import pandas as pd

from strategy.models import ProductCandidate


@dataclass(frozen=True)
class InventoryRecord:
    """Real product information provided by the boutique."""

    product_id: str
    name: str
    stock_quantity: int | None = None
    price: float | None = None
    category: str | None = None
    engagement_score: float | None = None  # Engagement rate in %

    def __post_init__(self):
        if not self.product_id.strip():
            raise ValueError("product_id must not be empty")

        if not self.name.strip():
            raise ValueError("Product name must not be empty")

        if self.stock_quantity is not None and self.stock_quantity < 0:
            raise ValueError("Stock quantity must be >= 0 or None")

        if self.price is not None and self.price < 0:
            raise ValueError("Price must be >= 0 or None")


def engagement_rate(views, likes, comments, shares) -> float | None:
    """Return (likes + comments + shares) / views in %, or None if unavailable."""
    values = [views, likes, comments, shares]
    if any(value is None or pd.isna(value) for value in values) or views <= 0:
        return None
    return (float(likes) + float(comments) + float(shares)) / float(views) * 100.0


def _is_missing(value) -> bool:
    try:
        return bool(pd.isna(value))
    except (TypeError, ValueError):
        return False


def _number(value, message: str) -> float:
    """A finite number, or a ValueError with the merchant-facing message."""
    if isinstance(value, bool):
        raise ValueError(message)
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValueError(message) from None
    if not isfinite(number):
        raise ValueError(message)
    return number


def _count(row: Mapping, key: str, label: str, name: str) -> int | None:
    value = row.get(key)
    if value is None or _is_missing(value):
        return None
    message = f"{name} : {label} doit être un nombre entier positif ou nul."
    number = _number(value, message)
    if number < 0 or number != int(number):
        raise ValueError(message)
    return int(number)


def _price(row: Mapping, name: str) -> float | None:
    value = row.get("price")
    if value is None or _is_missing(value):
        return None
    message = f"{name} : le prix doit être un nombre positif ou nul."
    number = _number(value, message)
    if number < 0:
        raise ValueError(message)
    return number


def parse_inventory_rows(rows: Iterable[Mapping]) -> list[InventoryRecord]:
    """Validate catalogue rows. Call this before saving them."""
    records = []

    for row in rows:
        raw_name = row.get("name")
        name = "" if raw_name is None or pd.isna(raw_name) else str(raw_name).strip()
        if not name:
            raise ValueError(f"Produit {row['product_id']} : le nom est obligatoire.")

        stock = _count(row, "stock_quantity", "le stock", name)
        metrics = [
            _count(row, "instagram_views", "le nombre de vues", name),
            _count(row, "instagram_likes", "le nombre de likes", name),
            _count(row, "instagram_comments", "le nombre de commentaires", name),
            _count(row, "instagram_shares", "le nombre de partages", name),
        ]
        rate = engagement_rate(*metrics)
        if rate is not None and rate > 100:
            raise ValueError(
                f"{name} : le total des likes, commentaires et partages dépasse "
                "le nombre de vues. Vérifiez les statistiques Instagram."
            )

        records.append(InventoryRecord(
            product_id=str(row["product_id"]),
            name=name,
            stock_quantity=stock,
            price=_price(row, name),
            category=row.get("category"),
            engagement_score=rate,
        ))

    return records


def apply_saved_inventory(
    candidates: Iterable[ProductCandidate],
    saved_rows: Mapping[str, Mapping],
) -> tuple[list[ProductCandidate], tuple[str, ...]]:
    """Apply persisted rows; report invalid ones instead of failing."""
    items = list(candidates)
    records = []
    problems = []

    for candidate in items:
        saved = saved_rows.get(candidate.product_id)
        if saved is None:
            continue
        # References and categories always come from the analysed catalogue.
        row = {
            **saved,
            "product_id": candidate.product_id,
            "name": saved.get("name") or candidate.name,
            "category": candidate.category,
        }
        try:
            records.extend(parse_inventory_rows([row]))
        except ValueError as error:
            problems.append(str(error))

    return apply_inventory(items, records), tuple(problems)


def build_inventory_index(
    records: Iterable[InventoryRecord],
) -> dict[str, InventoryRecord]:
    """Build a product_id -> inventory record dictionary."""

    inventory = {}

    for record in records:
        if record.product_id in inventory:
            raise ValueError(
                f"Duplicate inventory product: {record.product_id}"
            )

        inventory[record.product_id] = record

    return inventory


def apply_inventory(
    candidates: Iterable[ProductCandidate],
    records: Iterable[InventoryRecord],
) -> list[ProductCandidate]:
    """
    Enrich prediction candidates with real boutique inventory data.

    Unmatched products keep unknown stock.
    Existing prediction values are preserved when inventory fields
    are not provided.
    """

    inventory = build_inventory_index(records)
    enriched_candidates = []

    for candidate in candidates:
        record = inventory.get(candidate.product_id)

        if record is None:
            enriched_candidates.append(candidate)
            continue

        enriched = replace(
            candidate,
            name=record.name,
            stock_quantity=record.stock_quantity,
            engagement_score=record.engagement_score,
            price=(
                record.price
                if record.price is not None
                else candidate.price
            ),
            category=(
                record.category
                if record.category is not None
                else candidate.category
            ),
        )

        enriched_candidates.append(enriched)

    return enriched_candidates
