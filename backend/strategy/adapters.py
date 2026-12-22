
"""Adapters between LightGBM predictions and the Strategy Engine."""

from __future__ import annotations

import pandas as pd

from strategy.models import ProductCandidate


PREDICTION_COLUMN = "predicted_units_sold_next_7_days"


def predictions_to_candidates(
    predictions: pd.DataFrame,
    category: str | None = None,
    positive_only: bool = True,
) -> list[ProductCandidate]:

    required_columns = {
        PREDICTION_COLUMN,
        "units_sold_last_7_days",
        "units_sold_last_30_days",
        "price",
        "product_category_name",
    }

    missing = required_columns - set(predictions.columns)

    if missing:
        raise ValueError(
            f"Missing prediction columns: {sorted(missing)}"
        )

    df = predictions.copy()

    # Preserve product identifiers before filtering.
    if "product_id" in df.columns:
        df["_strategy_product_id"] = df["product_id"].astype(str)
    else:
        df["_strategy_product_id"] = df.index.astype(str)

    # Filter by product category.
    if category is not None:
        df = df[
            df["product_category_name"] == category
        ].copy()

    # Keep only positive predictions if requested.
    if positive_only:
        df = df[
            df[PREDICTION_COLUMN] > 0
        ].copy()

    candidates = []

    for _, row in df.iterrows():

        product_id = row["_strategy_product_id"]

        # A missing prediction is "no forecast", never zero demand.
        prediction = row[PREDICTION_COLUMN]
        price = row["price"]

        candidate = ProductCandidate(
            product_id=product_id,
            name=f"Produit {product_id}",
            predicted_units_7d=None if pd.isna(prediction) else float(prediction),
            units_sold_7d=float(
                row["units_sold_last_7_days"]
            ),
            units_sold_30d=float(
                row["units_sold_last_30_days"]
            ),
            stock_quantity=None,
            engagement_score=None,
            price=None if pd.isna(price) else float(price),
            category=str(row["product_category_name"]),
        )

        candidates.append(candidate)

    return candidates
