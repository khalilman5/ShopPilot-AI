"""Bridge: BusinessSnapshot (Part 1 data) → StrategyRequest (Part 3 pipeline).

    read_business_snapshot(db)          business_data: read-only database access
    predictions_to_candidates(...)      caller: Olist simulation, outside both
    request_from_snapshot(...)          here: merge, exactly as the application does
    run_strategy(request)               strategy.pipeline: no I/O

This module reads no database and calls no simulation. It merges the saved
catalogue into the simulated candidates with the application's own function
(strategy.inventory.apply_saved_inventory) and rebuilds the profile with
strategy.profile.profile_from_dict.
"""

from __future__ import annotations

from datetime import datetime
from typing import Iterable, Literal, Mapping

from business_data.snapshot import BusinessSnapshot, Quantity, SnapshotPrice, SnapshotProduct

from .brief import CampaignLike
from .inventory import apply_saved_inventory
from .models import ProductCandidate
from .pipeline import StrategyInputError, StrategyRequest
from .profile import profile_from_dict


def _raw(value: Quantity | SnapshotPrice):
    """The stored value, as storage.load_inventory would return it."""
    if value.status == "invalid":
        return value.raw
    return value.value if isinstance(value, Quantity) else value.amount


def saved_rows(snapshot: BusinessSnapshot) -> dict[str, dict]:
    """Snapshot products as the rows the application reads from SQLite."""
    def row(p: SnapshotProduct) -> dict:
        return {
            "product_id": p.product_id, "name": p.name, "stock_quantity": _raw(p.stock),
            "price": _raw(p.price), "category": p.category,
            "instagram_views": _raw(p.instagram.views), "instagram_likes": _raw(p.instagram.likes),
            "instagram_comments": _raw(p.instagram.comments),
            "instagram_shares": _raw(p.instagram.shares),
        }
    return {p.product_id: row(p) for p in snapshot.products}


def missing_reasons(snapshot: BusinessSnapshot) -> dict[str, dict[str, str]]:
    """Why saved values will be missing in the analysis (annotations only).

    A row refused by the application's validation is ignored as a whole: its stock,
    price and engagement are "invalid". Otherwise an invalid value is "invalid", an
    absent one "not_provided", and Instagram statistics entered with 0 view make the
    engagement "unavailable" (the rate cannot be computed).
    """
    from .inventory import parse_inventory_rows

    reasons: dict[str, dict[str, str]] = {}
    rows = saved_rows(snapshot)
    for product in snapshot.products:
        try:
            parse_inventory_rows([rows[product.product_id]])
        except ValueError:
            reasons[product.product_id] = {f: "invalid" for f in ("stock", "price", "engagement")}
            continue
        metrics = product.instagram
        values = (metrics.views, metrics.likes, metrics.comments, metrics.shares)
        fields = {}
        if product.stock.status == "invalid":
            fields["stock"] = "invalid"
        if product.price.status == "invalid":
            fields["price"] = "invalid"
        if any(v.status == "invalid" for v in values):
            fields["engagement"] = "invalid"
        elif all(v.status == "known" for v in values) and metrics.views.value == 0:
            fields["engagement"] = "unavailable"
        if fields:
            reasons[product.product_id] = fields
    return reasons


def request_from_snapshot(
    snapshot: BusinessSnapshot,
    candidates: Iterable[ProductCandidate],
    *,
    simulation_week: str,
    historical_prices: Mapping[str, float | None],
    language: Literal["fr", "ary"] | None = None,
    campaign: CampaignLike | None = None,
    campaign_product_id: str | None = None,
    generated_at: datetime | None = None,
) -> tuple[StrategyRequest, tuple[str, ...]]:
    """Build a pipeline request; also return the saved rows that were ignored as invalid."""
    if snapshot.profile is None:
        raise StrategyInputError("profile", "no business profile is saved in the database")
    if not snapshot.profile.valid:
        raise StrategyInputError("profile", f"the saved profile is invalid: "
                                            f"{snapshot.profile.validation_error}")
    profile = profile_from_dict(snapshot.profile.data)
    merged, problems = apply_saved_inventory(list(candidates), saved_rows(snapshot))
    request = StrategyRequest(
        profile=profile, candidates=tuple(merged), simulation_week=simulation_week,
        historical_prices=historical_prices, language=language, campaign=campaign,
        campaign_product_id=campaign_product_id, generated_at=generated_at,
        data_status=missing_reasons(snapshot),
    )
    return request, problems
