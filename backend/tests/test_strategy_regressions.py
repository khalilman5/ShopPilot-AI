"""Regression tests for the eight Strategy Agent faults found in the audit.

All values are mock data. No model, dataset, database or network is used.
"""

import itertools
import random
import unittest
from dataclasses import replace

from strategy import scoring
from strategy.inventory import (
    apply_inventory,
    apply_saved_inventory,
    engagement_rate,
    parse_inventory_rows,
)
from strategy.models import BusinessProfile, ProductCandidate
from strategy.scoring import rank_products


def product(product_id, units=10, **values):
    return ProductCandidate(product_id, f"Mock {product_id}", units, 5, 20, **values)


def row(product_id="A", **values):
    base = {
        "product_id": product_id,
        "name": f"Mock {product_id}",
        "stock_quantity": 10,
        "price": 100.0,
        "category": "mock",
        "instagram_views": None,
        "instagram_likes": None,
        "instagram_comments": None,
        "instagram_shares": None,
    }
    base.update(values)
    return base


def by_id(result):
    return {p.product_id: p for p in result.ranked_products}


class EngagementNormalizationTests(unittest.TestCase):
    """Faults 1 and 2: relative engagement and incomplete data."""

    def setUp(self):
        self.profile = BusinessProfile("Boutique mock")

    def test_adding_the_only_engagement_value_does_not_lower_the_score(self):
        without = [product("A", stock_quantity=10), product("B", stock_quantity=10)]
        with_rate = [replace(without[0], engagement_score=10.3), without[1]]

        scores = by_id(rank_products(with_rate, self.profile))

        self.assertEqual(scores["A"].engagement_score, 50.0)
        self.assertEqual(scores["A"].total_score, scores["B"].total_score)

    def test_above_median_engagement_beats_missing_and_below_median_loses(self):
        items = [
            product("HIGH", stock_quantity=10, engagement_score=8.0),
            product("LOW", stock_quantity=10, engagement_score=2.0),
            product("NONE", stock_quantity=10),
        ]

        ranked = rank_products(items, self.profile).ranked_products

        self.assertEqual([p.product_id for p in ranked], ["HIGH", "NONE", "LOW"])

    def test_engagement_is_relative_to_the_shop_not_to_100_percent(self):
        small = rank_products(
            [product("A", engagement_score=2), product("B", engagement_score=4)],
            self.profile,
        )
        large = rank_products(
            [product("A", engagement_score=10), product("B", engagement_score=20)],
            self.profile,
        )

        self.assertEqual(
            by_id(small)["B"].engagement_score, by_id(large)["B"].engagement_score
        )
        self.assertGreater(by_id(small)["B"].engagement_score, 50)

    def test_zero_engagement_is_measured_and_not_missing(self):
        scores = by_id(rank_products(
            [
                product("ZERO", engagement_score=0),
                product("GOOD", engagement_score=5),
                product("NONE"),
            ],
            self.profile,
        ))

        self.assertEqual(scores["ZERO"].engagement_score, 0)
        self.assertIsNone(scores["NONE"].engagement_score)

    def test_all_zero_engagement_is_neutral(self):
        scores = by_id(rank_products(
            [product("A", engagement_score=0), product("B", engagement_score=0)],
            self.profile,
        ))

        self.assertEqual(scores["A"].engagement_score, 50)

    def test_data_coverage_is_reported(self):
        scores = by_id(rank_products(
            [product("FULL", stock_quantity=5, engagement_score=3), product("PART")],
            self.profile,
        ))

        self.assertEqual(scores["FULL"].data_coverage, 1.0)
        self.assertAlmostEqual(scores["PART"].data_coverage, 1 / 3, places=4)
        self.assertTrue(any("incomplètes" in w for w in scores["PART"].warnings))

    def test_criterion_missing_everywhere_is_excluded_without_penalty(self):
        result = rank_products([product("A", 10), product("B", 5)], self.profile)

        self.assertEqual(result.objective_weights_used, {"increase_sales": 1.0})
        for scored in result.ranked_products:
            self.assertEqual(scored.data_coverage, 1.0)
            self.assertEqual(scored.total_score, scored.known_criteria_score)


class RecommendationTests(unittest.TestCase):
    """Fault 3: an out-of-stock product must never be recommended."""

    def test_no_recommendation_when_everything_is_out_of_stock(self):
        result = rank_products(
            [product("A", stock_quantity=0), product("B", stock_quantity=0)],
            BusinessProfile("Boutique mock"),
        )

        self.assertIsNone(result.recommended_product)
        self.assertEqual(len(result.ranked_products), 2)
        self.assertTrue(any("Aucun produit éligible" in n for n in result.decision_notes))

    def test_in_stock_product_is_recommended_over_stronger_stock_out(self):
        result = rank_products(
            [product("OUT", 100, stock_quantity=0), product("IN", 1, stock_quantity=3)],
            BusinessProfile("Boutique mock"),
        )

        self.assertEqual(result.recommended_product.product_id, "IN")

    def test_no_recommendation_without_products(self):
        result = rank_products([], BusinessProfile("Boutique mock"))
        self.assertIsNone(result.recommended_product)

    def test_stock_out_warning_does_not_depend_on_objectives(self):
        result = rank_products(
            [product("A", stock_quantity=0)],
            BusinessProfile("Boutique mock", objectives=("increase_sales",)),
        )

        self.assertTrue(
            any("Rupture confirmée" in w for w in result.ranked_products[0].warnings)
        )


class SavedInventoryTests(unittest.TestCase):
    """Fault 4: saved data feeds the first ranking."""

    def test_saved_stock_and_engagement_are_applied(self):
        saved = {"A": row(
            name="Sac mock", stock_quantity=12, instagram_views=1000,
            instagram_likes=85, instagram_comments=10, instagram_shares=8,
        )}

        items, problems = apply_saved_inventory([product("A"), product("B")], saved)

        self.assertEqual(problems, ())
        self.assertEqual(items[0].name, "Sac mock")
        self.assertEqual(items[0].stock_quantity, 12)
        self.assertAlmostEqual(items[0].engagement_score, 10.3)
        self.assertIsNone(items[1].stock_quantity)

    def test_invalid_saved_row_is_reported_and_others_still_apply(self):
        saved = {
            "A": row("A", instagram_views=10, instagram_likes=50,
                     instagram_comments=0, instagram_shares=0),
            "B": row("B", stock_quantity=7),
        }

        items, problems = apply_saved_inventory([product("A"), product("B")], saved)

        self.assertEqual(len(problems), 1)
        self.assertIsNone(items[0].stock_quantity)
        self.assertEqual(items[1].stock_quantity, 7)

    def test_clearing_metrics_clears_previous_engagement(self):
        items = apply_inventory(
            [product("A", engagement_score=9)], parse_inventory_rows([row()])
        )
        self.assertIsNone(items[0].engagement_score)


class WeightTests(unittest.TestCase):
    """Fault 5 and the approved weighting decision."""

    def test_default_weights_are_equal(self):
        result = rank_products(
            [product("A", stock_quantity=1, engagement_score=1), product("B")],
            BusinessProfile("Boutique mock"),
        )

        for weight in result.objective_weights_used.values():
            self.assertAlmostEqual(weight, 1 / 3, places=4)

    def test_changing_objectives_changes_the_ranking(self):
        items = [product("DEMAND", 20, stock_quantity=2),
                 product("STOCK", 5, stock_quantity=50)]

        sales = rank_products(
            items, BusinessProfile("Mock", objectives=("increase_sales",)))
        stock = rank_products(
            items, BusinessProfile("Mock", objectives=("clear_stock",)))

        self.assertEqual(sales.recommended_product.product_id, "DEMAND")
        self.assertEqual(stock.recommended_product.product_id, "STOCK")

    def test_merchant_can_adjust_weights(self):
        items = [product("DEMAND", 20, stock_quantity=2),
                 product("STOCK", 5, stock_quantity=50)]
        objectives = ("increase_sales", "clear_stock")

        def best(sales, stock):
            return rank_products(items, BusinessProfile(
                "Mock", objectives=objectives,
                objective_weights={"increase_sales": sales, "clear_stock": stock},
            )).recommended_product.product_id

        self.assertEqual(best(9, 1), "DEMAND")
        self.assertEqual(best(1, 9), "STOCK")


class InventoryValidationTests(unittest.TestCase):
    """Fault 6: invalid rows are rejected before anything is saved."""

    def test_interactions_above_views_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "Mock A"):
            parse_inventory_rows([row(
                instagram_views=100, instagram_likes=80,
                instagram_comments=20, instagram_shares=10,
            )])

    def test_invalid_numbers_are_rejected(self):
        for values in (
            {"stock_quantity": 1.5}, {"stock_quantity": -1},
            {"instagram_views": -1}, {"instagram_likes": 2.5}, {"name": None},
        ):
            with self.subTest(values), self.assertRaises(ValueError):
                parse_inventory_rows([row(**values)])

    def test_missing_values_stay_unknown_and_zero_stays_zero(self):
        nan = float("nan")
        records = parse_inventory_rows([
            row("A", stock_quantity=nan, instagram_views=nan),
            row("B", stock_quantity=0),
        ])

        self.assertIsNone(records[0].stock_quantity)
        self.assertIsNone(records[0].engagement_score)
        self.assertEqual(records[1].stock_quantity, 0)

    def test_engagement_rate_is_unavailable_without_usable_views(self):
        self.assertIsNone(engagement_rate(0, 0, 0, 0))
        self.assertIsNone(engagement_rate(None, 1, 1, 1))
        self.assertIsNone(engagement_rate(100, 1, None, 1))
        self.assertEqual(engagement_rate(100, 0, 0, 0), 0)


class RelativeScaleTests(unittest.TestCase):
    """Fault 7: no comparison possible means a neutral value, not 100."""

    def test_single_product_is_neutral_and_flagged(self):
        result = rank_products(
            [product("A", stock_quantity=5)], BusinessProfile("Mock"))

        self.assertEqual(result.ranked_products[0].demand_score, 50)
        self.assertEqual(result.ranked_products[0].stock_score, 50)
        self.assertTrue(any("Un seul produit" in gap for gap in result.data_gaps))

    def test_tied_products_are_neutral_and_flagged(self):
        result = rank_products([product("A"), product("B")], BusinessProfile("Mock"))

        self.assertEqual([p.demand_score for p in result.ranked_products], [50, 50])
        self.assertTrue(any("identiques" in gap for gap in result.data_gaps))

    def test_zero_stock_never_gets_the_neutral_value(self):
        result = rank_products(
            [product("A", stock_quantity=0)], BusinessProfile("Mock"))
        self.assertEqual(result.ranked_products[0].stock_score, 0)


class SoldOutInfluenceTests(unittest.TestCase):
    """A sold-out product must not change anything for available products."""

    OBJECTIVES = ("increase_sales", "clear_stock", "increase_engagement")

    def available(self, result):
        return [p for p in result.ranked_products if p.eligible_for_promotion]

    def assert_no_influence(self, items, sold_out, profile):
        without = rank_products(items, profile)
        mixed = rank_products(sold_out[:1] + items + sold_out[1:], profile)

        # Compares order and every field: scores, coverage, reasons and warnings.
        self.assertEqual(self.available(mixed), self.available(without))
        self.assertEqual(mixed.recommended_product, without.recommended_product)
        self.assertEqual(mixed.objective_weights_used, without.objective_weights_used)
        self.assertEqual(mixed.data_gaps, without.data_gaps)

    def test_reported_case_keeps_the_same_recommendation(self):
        items = [product("A", 10, stock_quantity=10), product("B", 6, stock_quantity=16)]
        profile = BusinessProfile("Mock", objectives=("increase_sales", "clear_stock"))

        self.assertEqual(
            rank_products(items, profile).recommended_product.product_id, "B")
        for demand in (0, 6, 10, 15, 100):
            with self.subTest(demand):
                self.assert_no_influence(
                    items, [product("SOLD", demand, stock_quantity=0)], profile)

    def test_sold_out_engagement_does_not_move_the_median(self):
        items = [product("A", engagement_score=2), product("B", engagement_score=4)]
        self.assert_no_influence(
            items, [product("SOLD", stock_quantity=0, engagement_score=90)],
            BusinessProfile("Mock"))

    def test_data_known_only_for_sold_out_products_does_not_activate_a_criterion(self):
        items = [product("A", 10), product("B", 5)]
        self.assert_no_influence(
            items, [product("SOLD", stock_quantity=0, engagement_score=5)],
            BusinessProfile("Mock"))

    def test_random_shops(self):
        rng = random.Random(2026)
        subsets = [
            c for size in (1, 2, 3) for c in itertools.combinations(self.OBJECTIVES, size)
        ]

        def mock(product_id, stock):
            return product(
                product_id,
                rng.choice([None, 0, round(rng.uniform(0, 30), 2)]),
                stock_quantity=stock,
                engagement_score=rng.choice([None, 0, round(rng.uniform(0, 20), 2)]),
            )

        for case in range(2000):
            items = [
                mock(f"A{i}", rng.choice([None, rng.randint(1, 60)]))
                for i in range(rng.randint(1, 5))
            ]
            sold_out = [mock(f"S{i}", 0) for i in range(rng.randint(1, 3))]
            profile = BusinessProfile(
                "Mock", objectives=rng.choice(subsets),
                objective_weights={o: rng.randint(1, 10) for o in self.OBJECTIVES},
            )
            with self.subTest(case):
                self.assert_no_influence(items, sold_out, profile)

    def test_sold_out_product_stays_visible_and_flagged(self):
        result = rank_products(
            [product("SOLD", 100, stock_quantity=0), product("A", 1, stock_quantity=5),
             product("B", 2, stock_quantity=9)],
            BusinessProfile("Mock"),
        )
        last = result.ranked_products[-1]

        self.assertEqual(len(result.ranked_products), 3)
        self.assertEqual(last.product_id, "SOLD")
        self.assertFalse(last.eligible_for_promotion)
        self.assertEqual(last.stock_score, 0)
        self.assertTrue(0 <= last.total_score <= 100)
        self.assertTrue(any("Rupture confirmée" in w for w in last.warnings))


class DeadCodeTests(unittest.TestCase):
    """Fault 8."""

    def test_unfinished_stock_function_is_removed(self):
        self.assertFalse(hasattr(scoring, "_stock_score"))


if __name__ == "__main__":
    unittest.main()
