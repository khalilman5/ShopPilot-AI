
import unittest

from strategy.models import BusinessProfile, ProductCandidate
from strategy.scoring import rank_products


class StrategyScoringTests(unittest.TestCase):

    def setUp(self):
        self.profile = BusinessProfile(
            business_name="Boutique Demo"
        )

    def test_ranks_products_and_explains_missing_signals(self):
        products = [
            ProductCandidate("A", "Sac A", 18, 10, 30),
            ProductCandidate("B", "Sac B", 12, 8, 20),
        ]

        result = rank_products(products, self.profile)

        self.assertEqual(result.ranked_products[0].product_id, "A")
        self.assertTrue(
            any("Stock indisponible" in gap for gap in result.data_gaps)
        )
        self.assertTrue(
            any("Instagram" in gap for gap in result.data_gaps)
        )

    def test_out_of_stock_product_is_not_eligible_for_promotion(self):
        products = [
            ProductCandidate("A", "Sac A", 18, 10, 30, stock_quantity=0),
            ProductCandidate("B", "Sac B", 12, 8, 20, stock_quantity=15),
        ]

        result = rank_products(products, self.profile)
        by_id = {p.product_id: p for p in result.ranked_products}

        self.assertFalse(by_id["A"].eligible_for_promotion)
        self.assertTrue(by_id["B"].eligible_for_promotion)

    def test_engagement_signal_is_used_when_present(self):
        products = [
            ProductCandidate(
                "A", "Sac A", 10, 5, 20,
                stock_quantity=10,
                engagement_score=20
            ),
            ProductCandidate(
                "B", "Sac B", 10, 5, 20,
                stock_quantity=10,
                engagement_score=90
            ),
        ]

        result = rank_products(products, self.profile)
        by_id = {p.product_id: p for p in result.ranked_products}

        self.assertGreater(
            by_id["B"].total_score,
            by_id["A"].total_score
        )

    def test_zero_stock_is_distinct_from_unknown_stock(self):
        products = [
            ProductCandidate("A", "Sac A", 10, stock_quantity=0),
            ProductCandidate("B", "Sac B", 10, stock_quantity=None),
        ]

        result = rank_products(products, self.profile)
        by_id = {p.product_id: p for p in result.ranked_products}

        self.assertFalse(by_id["A"].eligible_for_promotion)
        self.assertTrue(by_id["B"].eligible_for_promotion)
        self.assertIsNone(by_id["B"].stock_score)

    def test_all_objectives_are_used_when_all_signals_are_available(self):
        products = [
            ProductCandidate(
                "A", "Sac A", 18, 10, 30,
                stock_quantity=20,
                engagement_score=80,
            ),
            ProductCandidate(
                "B", "Sac B", 12, 8, 20,
                stock_quantity=40,
                engagement_score=60,
            ),
        ]

        profile = BusinessProfile(
            business_name="Boutique Demo",
            objective_weights={
                "increase_sales": 0.40,
                "clear_stock": 0.35,
                "increase_engagement": 0.25,
            },
        )
        result = rank_products(products, profile)

        self.assertAlmostEqual(
            result.objective_weights_used["increase_sales"], 0.40
        )
        self.assertAlmostEqual(
            result.objective_weights_used["clear_stock"], 0.35
        )
        self.assertAlmostEqual(
            result.objective_weights_used["increase_engagement"], 0.25
        )

    def test_reports_selected_and_unavailable_objectives(self):
        products = [
            ProductCandidate("A", "Sac A", 18, 10, 30),
            ProductCandidate("B", "Sac B", 12, 8, 20),
        ]

        result = rank_products(products, self.profile)

        self.assertEqual(
            result.selected_objectives,
            ("increase_sales", "clear_stock", "increase_engagement"),
        )
        self.assertEqual(
            result.evaluable_objectives,
            ("increase_sales",),
        )
        self.assertEqual(
            result.unavailable_objectives,
            ("clear_stock", "increase_engagement"),
        )


if __name__ == "__main__":
    unittest.main()
