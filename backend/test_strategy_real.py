
"""End-to-end test: Olist + LightGBM + Strategy Engine."""

import sys
from pathlib import Path

# Make the existing prediction module importable.
ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "olist_simulation"))

from test_inference import predict_week

from strategy.adapters import predictions_to_candidates
from strategy.models import BusinessProfile
from strategy.scoring import rank_products


def main():
    date = "2018-06-16"
    category = "fashion_bags_accessories"

    print("\n1. Running LightGBM predictions...")

    predictions = predict_week(date)

    print(f"Total predicted products: {len(predictions)}")

    print("\n2. Converting predictions into candidates...")

    candidates = predictions_to_candidates(
        predictions,
        category=category,
        positive_only=True,
    )

    print(f"Eligible candidates: {len(candidates)}")

    if not candidates:
        print("No positive predictions for this category.")
        return

    print("\n3. Running Strategy Engine...")

    profile = BusinessProfile(
        business_name="ShopPilot Demo Boutique",
    )

    result = rank_products(candidates, profile)

    print("\n========== STRATEGY RESULTS ==========")
    print(f"Business: {result.business_name}")
    print(f"Products analyzed: {len(result.ranked_products)}")

    print("\nObjective weights used:")
    for objective, weight in result.objective_weights_used.items():
        print(f"  {objective}: {weight:.2%}")

    print("\nTOP 5 STRATEGIC PRODUCTS:")

    for rank, product in enumerate(result.ranked_products[:5], start=1):
        print(f"\n#{rank} - {product.name}")
        print(f"  Product ID: {product.product_id}")
        print(f"  Total score: {product.total_score}/100")
        print(f"  Demand score: {product.demand_score}/100")
        print(f"  Eligible: {product.eligible_for_promotion}")

        for reason in product.reasons:
            print(f"  Reason: {reason}")

        for warning in product.warnings:
            print(f"  Warning: {warning}")

    print("\nDATA GAPS:")
    for gap in result.data_gaps:
        print(f"  - {gap}")

    print("\n======================================")
    print("Real-data Strategy test completed.")


if __name__ == "__main__":
    main()
