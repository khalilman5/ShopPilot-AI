
import unittest
import pandas as pd

from strategy.adapters import predictions_to_candidates


class StrategyAdapterTests(unittest.TestCase):

    def test_converts_lightgbm_predictions(self):
        predictions = pd.DataFrame(
            {
                "predicted_units_sold_next_7_days": [18.5, 12.0],
                "units_sold_last_7_days": [10, 8],
                "units_sold_last_30_days": [30, 20],
                "price": [45.0, 60.0],
                "product_category_name": [
                    "fashion_bags_accessories",
                    "fashion_bags_accessories",
                ],
            },
            index=["product_A", "product_B"],
        )

        candidates = predictions_to_candidates(
            predictions,
            category="fashion_bags_accessories",
        )

        self.assertEqual(len(candidates), 2)
        self.assertEqual(candidates[0].product_id, "product_A")
        self.assertEqual(candidates[0].predicted_units_7d, 18.5)
        self.assertIsNone(candidates[0].stock_quantity)
        self.assertIsNone(candidates[0].engagement_score)

    def test_filters_category(self):
        predictions = pd.DataFrame(
            {
                "predicted_units_sold_next_7_days": [18.5, 12.0],
                "units_sold_last_7_days": [10, 8],
                "units_sold_last_30_days": [30, 20],
                "price": [45.0, 60.0],
                "product_category_name": [
                    "fashion_bags_accessories",
                    "electronics",
                ],
            },
            index=["A", "B"],
        )

        candidates = predictions_to_candidates(
            predictions,
            category="fashion_bags_accessories",
        )

        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0].product_id, "A")


if __name__ == "__main__":
    unittest.main()
