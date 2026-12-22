"""Scoring integrity: regression tests for the audited defects (engagement, demand,
coverage, eligibility, contributions). Pure Python: no database, model or LLM.
"""

import math
import unittest

import pandas as pd

from strategy.adapters import predictions_to_candidates
from strategy.models import BusinessProfile, ProductCandidate
from strategy.scoring import _relative_engagement, rank_products

ALL = ("increase_sales", "clear_stock", "increase_engagement")


def profile(objectives=ALL, **weights):
    return BusinessProfile("Test", objectives=objectives,
                           objective_weights={o: weights.get(o, 1.0) for o in objectives})


def item(pid, demand=5.0, stock=10, engagement=None, units_7d=1.0, units_30d=4.0):
    return ProductCandidate(pid, f"Sac {pid}", demand, units_7d, units_30d, stock, engagement)


def scores(items, objectives=ALL, **weights):
    result = rank_products(items, profile(objectives, **weights))
    return result, {p.product_id: p for p in result.ranked_products}


class EngagementNormalizationTests(unittest.TestCase):
    """Defect 1: engagement % is compared within the shop, never used as a score."""

    def engagement(self, *rates):
        _, by_id = scores([item(chr(65 + i), engagement=r) for i, r in enumerate(rates)],
                          ("increase_engagement",))
        return [by_id[chr(65 + i)].engagement_score for i in range(len(rates))]

    def test_percentage_is_not_a_score(self):
        # 10.3 % alone is "the shop's level", not 10.3/100.
        self.assertEqual(self.engagement(10.3), [50.0])

    def test_zero_five_and_ten_percent(self):
        # centre = median 5 %: 10 % is twice the centre (75), 0 % gives 0.
        self.assertEqual(self.engagement(0.0, 5.0, 10.0), [0.0, 50.0, 75.0])

    def test_ties_and_single_product_are_neutral(self):
        self.assertEqual(self.engagement(4.0, 4.0), [50.0, 50.0])
        self.assertEqual(self.engagement(0.0, 0.0), [50.0, 50.0])
        self.assertEqual(self.engagement(7.0), [50.0])

    def test_zero_median_no_longer_gives_an_artificial_maximum(self):
        # Before: 0.1 % -> 100 and a measured 0 % -> 50 (like unknown data).
        low, low2, high = self.engagement(0.0, 0.0, 0.1)
        self.assertEqual((low, low2), (0.0, 0.0))
        centre = 0.1 / 3  # mean, as the median is 0 %
        self.assertAlmostEqual(high, round(50 + 25 * math.log2(0.1 / centre), 2))
        self.assertLess(high, 100.0)

    def test_higher_engagement_never_scores_lower(self):
        rates = [0.0, 0.5, 1.0, 2.0, 4.0, 9.0, 30.0]
        values = self.engagement(*rates)
        self.assertEqual(values, sorted(values))

    def test_missing_views_stay_unavailable(self):
        _, by_id = scores([item("A", engagement=None), item("B", engagement=3.0)],
                          ("increase_engagement",))
        self.assertIsNone(by_id["A"].engagement_score)
        self.assertEqual(by_id["A"].data_coverage, 0.0)

    def test_invalid_engagement_is_rejected(self):
        for bad in (-1.0, 100.5, float("nan"), float("inf")):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                item("A", engagement=bad)

    def test_function_is_bounded(self):
        self.assertEqual(_relative_engagement(1000.0, [0.01, 1000.0, 0.02]), 100.0)


class DemandNormalizationTests(unittest.TestCase):
    """Defect 7: no artificial 100 for one, tied or all-zero products; invalid refused."""

    def demand(self, *values):
        _, by_id = scores([item(chr(65 + i), demand=v) for i, v in enumerate(values)],
                          ("increase_sales",))
        return [by_id[chr(65 + i)].demand_score for i in range(len(values))]

    def test_one_tied_and_all_zero_are_neutral(self):
        self.assertEqual(self.demand(9.0), [50.0])
        self.assertEqual(self.demand(4.0, 4.0), [50.0, 50.0])
        self.assertEqual(self.demand(0.0, 0.0), [50.0, 50.0])

    def test_relative_demand(self):
        self.assertEqual(self.demand(2.0, 4.0, 6.0), [0.0, 50.0, 100.0])

    def test_missing_demand_is_not_zero(self):
        self.assertEqual(self.demand(None, 4.0, 8.0), [None, 0.0, 100.0])

    def test_invalid_demand_and_history_are_rejected(self):
        for field, value in (("demand", float("nan")), ("demand", float("inf")),
                             ("demand", -1.0), ("units_7d", float("nan")),
                             ("units_30d", float("inf"))):
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                item("A", **{field: value})
        with self.assertRaises(ValueError):
            ProductCandidate("A", "Sac", 1.0, price=float("inf"))

    def test_adapter_keeps_a_missing_forecast_unavailable(self):
        frame = pd.DataFrame({
            "predicted_units_sold_next_7_days": [float("nan"), 3.0],
            "units_sold_last_7_days": [1, 1], "units_sold_last_30_days": [4, 4],
            "price": [float("nan"), 10.0], "product_category_name": ["bags", "bags"],
        }, index=["A", "B"])
        a, b = predictions_to_candidates(frame, positive_only=False)
        self.assertIsNone(a.predicted_units_7d)  # never 0
        self.assertIsNone(a.price)
        self.assertEqual(b.predicted_units_7d, 3.0)
        self.assertEqual([c.product_id for c in predictions_to_candidates(frame)], ["B"])

    def test_scores_are_always_finite(self):
        result, _ = scores([item("A", demand=0.0, stock=0, engagement=0.0),
                            item("B", demand=None, stock=None, engagement=None),
                            item("C", demand=1e9, stock=10**9, engagement=100.0)])
        for p in result.ranked_products:
            for value in (p.total_score, p.demand_score, p.stock_score, p.engagement_score,
                          p.trend_score):
                if value is not None:
                    self.assertTrue(math.isfinite(value) and 0 <= value <= 100)


class CoverageTests(unittest.TestCase):
    """Defect 2: coverage is per product, visible, and missing data never wins a tie."""

    def test_identical_products_with_less_data_rank_after(self):
        # Before: A (no Instagram data) and B (measured) both 50.27, A ranked first.
        result, by_id = scores([item("A", engagement=None), item("B", engagement=10.3)])
        self.assertEqual(by_id["A"].total_score, by_id["B"].total_score)
        self.assertEqual([p.product_id for p in result.ranked_products], ["B", "A"])
        self.assertEqual((by_id["A"].data_status, by_id["B"].data_status), ("partial", "complete"))
        self.assertAlmostEqual(by_id["A"].data_coverage, 2 / 3, places=3)

    def test_order_of_input_does_not_matter(self):
        first = [p.product_id for p in scores([item("A", engagement=None),
                                               item("B", engagement=3.0)])[0].ranked_products]
        second = [p.product_id for p in scores([item("B", engagement=3.0),
                                                item("A", engagement=None)])[0].ranked_products]
        self.assertEqual(first, second)

    def test_missing_is_neutral_never_zero(self):
        _, by_id = scores([item("A", stock=None), item("B", stock=0), item("C", stock=20)],
                          ("clear_stock",))
        self.assertIsNone(by_id["A"].stock_score)
        self.assertEqual(by_id["A"].total_score, 50.0)  # neutral, not 0
        self.assertEqual(by_id["A"].data_status, "none")

    def test_no_measured_criterion(self):
        _, by_id = scores([item("A", demand=None)], ("increase_sales",))
        self.assertEqual((by_id["A"].data_status, by_id["A"].total_score), ("none", 50.0))


class ContributionTests(unittest.TestCase):
    """Phase 3: the numerical breakdown is the engine's own formula."""

    CASES = [
        [item("A", 12, 10, 8.0, 6, 20), item("B", 4, 40, 2.0, 3, 18),
         item("C", 7.5, None, None, 5, 12), item("D", 30, 0, 15.0, 9, 25),
         item("E", None, 22, None, 2, 9)],
        [item("A", engagement=None), item("B", engagement=10.3)],
        [item("A", demand=0.0, stock=0, engagement=0.0)],
    ]

    def test_contributions_sum_to_the_total_score(self):
        for objectives, weights in ((ALL, {}), (("increase_sales",), {}),
                                    (("clear_stock", "increase_engagement"), {}),
                                    (ALL, {"increase_sales": 7, "clear_stock": 2,
                                           "increase_engagement": 1})):
            for case in self.CASES:
                result, _ = scores(case, objectives, **weights)
                for p in result.ranked_products:
                    with self.subTest(objectives=objectives, product=p.product_id):
                        self.assertAlmostEqual(sum(c.weight for c in p.contributions), 1.0, places=3)
                        self.assertAlmostEqual(sum(c.contribution for c in p.contributions),
                                               p.total_score, delta=0.01)
                        for c in p.contributions:
                            # weight (4 decimals) and value_used (2) are rounded for display;
                            # contribution is computed before rounding.
                            self.assertAlmostEqual(c.contribution, c.weight * c.value_used, delta=0.005)
                            if c.status == "missing":
                                self.assertIsNone(c.normalized_score)
                                self.assertEqual(c.value_used, 50.0)

    def test_documented_example(self):
        # Equal weights, three objectives: demand 75 % and trend 25 % of the sales third.
        _, by_id = scores(self.CASES[0])
        rows = {c.criterion: c for c in by_id["A"].contributions}
        self.assertEqual([c.criterion for c in by_id["A"].contributions],
                         ["demand", "trend", "stock", "engagement"])
        self.assertEqual((rows["demand"].weight, rows["trend"].weight), (0.25, 0.0833))
        self.assertEqual(rows["stock"].weight, 0.3333)
        self.assertEqual(rows["demand"].normalized_score, by_id["A"].demand_score)
        self.assertEqual(rows["engagement"].normalized_score, by_id["A"].engagement_score)
        e = {c.criterion: c for c in by_id["E"].contributions}  # no forecast
        self.assertEqual((e["demand"].status, e["trend"].status), ("missing", "missing"))

    def test_rows_follow_the_selected_objectives(self):
        _, by_id = scores(self.CASES[0], ("clear_stock",))
        self.assertEqual([c.criterion for c in by_id["A"].contributions], ["stock"])
        self.assertEqual(by_id["A"].contributions[0].weight, 1.0)


class EligibilityTests(unittest.TestCase):
    """Defect 3: known zero stock is never recommended; unknown stays unknown."""

    def test_all_out_of_stock_has_no_recommendation(self):
        result, _ = scores([item("A", demand=9, stock=0), item("B", demand=2, stock=0)])
        self.assertIsNone(result.recommended_product)
        self.assertFalse(any(p.eligible_for_promotion for p in result.ranked_products))
        self.assertTrue(any("Aucun produit éligible" in n for n in result.decision_notes))

    def test_only_the_available_product_can_be_recommended(self):
        result, _ = scores([item("A", demand=9, stock=0), item("B", demand=2, stock=3),
                            item("C", demand=8, stock=0)])
        self.assertEqual(result.recommended_product.product_id, "B")
        self.assertEqual(result.ranked_products[0].product_id, "B")

    def test_unknown_stock_is_not_out_of_stock(self):
        result, by_id = scores([item("A", stock=None), item("B", stock=None)])
        self.assertTrue(all(p.eligible_for_promotion for p in result.ranked_products))
        self.assertTrue(any("Stock inconnu" in w for w in by_id["A"].warnings))
        mixed, by_id = scores([item("A", demand=9, stock=None), item("B", demand=2, stock=0)])
        self.assertEqual(mixed.recommended_product.product_id, "A")
        self.assertFalse(by_id["B"].eligible_for_promotion)

    def test_invalid_stock_is_rejected(self):
        for bad in (-1,):
            with self.assertRaises(ValueError):
                item("A", stock=bad)

    def test_empty_candidate_list(self):
        result = rank_products([], profile())
        self.assertEqual(result.ranked_products, ())
        self.assertIsNone(result.recommended_product)


if __name__ == "__main__":
    unittest.main()
