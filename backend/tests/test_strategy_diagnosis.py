"""J1: deterministic diagnosis, grounded in evidence, without new decisions."""

import json
import re
import unittest

from pydantic import ValidationError

from strategy.channels import select_channels
from strategy.context import build_context
from strategy.diagnosis import Diagnosis, Observation, Readiness, build_diagnosis
from strategy.models import BusinessProfile, ProductCandidate
from strategy.scoring import rank_products

A, B, C = "a" * 32, "b" * 32, "c" * 32


def profile(**values):
    base = dict(
        business_name="Boutique Démo", objectives=("increase_sales",),
        objective_weights={"increase_sales": 5}, budget_mad=2000.0, available_minutes=450,
        city="Rabat", business_type="fashion", sector="sacs à main",
        available_channels=("instagram",), target_customers="Jeunes femmes actives",
        target_customers_basis="assumption", has_physical_store=False,
        has_customer_contacts=False,
    )
    base.update(values)
    return BusinessProfile(**base)


def item(pid, name, projection, u7, u30, stock, engagement, price):
    return ProductCandidate(pid, name, projection, u7, u30, stock, engagement, price)


def default_items():
    return [
        item(A, "Sac rose", 2.0, 3.0, 9.0, 12, 10.0, 250.0),
        item(B, "Sac noir", 1.0, 2.0, 8.0, 5, 2.0, 450.0),
        item(C, f"Produit {C}", 0.5, 1.0, 2.0, None, None, 49.9),
    ]


def diagnose(prof=None, items=None, history=None, channels=True):
    prof = prof or profile()
    items = items or default_items()
    ctx = build_context(prof, items, simulation_week="2018-06-16",
                        historical_prices=history if history is not None
                        else {A: 49.0, B: 89.9, C: 49.9})
    result = rank_products(items, prof)
    return build_diagnosis(ctx, result, select_channels(prof) if channels else None), ctx, result


def all_observations(d):
    obs = list(d.situation) + list(d.opportunities) + list(d.risks) + list(d.data_quality.notes)
    for p in d.products:
        obs += list(p.strengths) + list(p.weaknesses)
    return obs


class GroundingTests(unittest.TestCase):

    def test_every_citation_exists_in_the_context(self):
        d, ctx, _ = diagnose()
        missing = {m.id for m in ctx.missing}
        for obs in all_observations(d):
            with self.subTest(observation=obs.id):
                for evidence_id in obs.evidence_ids:
                    self.assertTrue(ctx.has(evidence_id), evidence_id)
                for missing_id in obs.missing_ids:
                    self.assertIn(missing_id, missing)

    def test_observation_identifiers_are_unique(self):
        d, _, _ = diagnose()
        ids = [o.id for o in all_observations(d)]
        self.assertEqual(len(ids), len(set(ids)))

    def test_facts_and_assumptions_need_evidence(self):
        with self.assertRaises(ValidationError):
            Observation(id="x", category="risk", subject="business", statement="x", basis="fact")
        with self.assertRaises(ValidationError):
            Observation(id="x", category="risk", subject="business", statement="x", basis="missing")

    def test_no_invented_customer_market_or_sales_claims(self):
        forbidden = re.compile(
            r"clientes? (adorent|préfèrent|aiment)|tendance du marché|marché|chiffre d'affaires|"
            r"conversion|taux de vente|best-seller|succès|populaire", re.IGNORECASE)
        for prof in (profile(), profile(objectives=("increase_sales", "clear_stock",
                                                     "increase_engagement"),
                                        objective_weights={"increase_sales": 1, "clear_stock": 1,
                                                           "increase_engagement": 1})):
            d, _, _ = diagnose(prof)
            texts = [o.statement for o in all_observations(d)] + [p.explanation for p in d.products]
            for text in texts:
                with self.subTest(text=text):
                    self.assertIsNone(forbidden.search(text))

    def test_simulated_demand_is_always_labelled(self):
        d, _, _ = diagnose()
        for obs in all_observations(d):
            if "demande" in obs.statement.lower() and obs.category in ("strength", "weakness"):
                self.assertIn("simulation Olist", obs.statement)


class ComparisonTests(unittest.TestCase):

    def test_diagnosis_follows_the_existing_ranking(self):
        d, _, result = diagnose()
        self.assertEqual([p.product_id for p in d.products],
                         [p.product_id for p in result.ranked_products])
        self.assertEqual([p.strategic_score for p in d.products],
                         [p.total_score for p in result.ranked_products])
        self.assertEqual(d.selected_product_id, result.recommended_product.product_id)
        self.assertEqual(sum(p.selected for p in d.products), 1)

    def test_selected_and_rejected_products_are_explained(self):
        d, _, _ = diagnose()
        selected = next(p for p in d.products if p.selected)
        self.assertIn("pas une probabilité", selected.explanation)
        for product in d.products:
            if not product.selected:
                self.assertTrue(product.explanation.startswith("Non retenu"))
                self.assertGreater(product.gap_to_selected, 0)
        second = d.products[1]
        self.assertIn("principal écart", second.explanation)

    def test_sold_out_product_is_explained_as_ineligible(self):
        d, _, _ = diagnose(items=[item(A, "Sac rose", 2.0, 3.0, 9.0, 0, 10.0, 250.0),
                                  item(B, "Sac noir", 1.0, 2.0, 8.0, 5, 2.0, 450.0)])
        sold_out = next(p for p in d.products if p.product_id == A)
        self.assertFalse(sold_out.selected)
        self.assertIn("rupture confirmée", sold_out.explanation)
        self.assertEqual(d.selected_product_id, B)

    def test_near_tie_is_reported(self):
        d, _, _ = diagnose(items=[item(A, "Sac rose", 2.0, 3.0, 9.0, 5, None, 250.0),
                                  item(B, "Sac noir", 2.0, 3.0, 9.0, 5, None, 450.0)])
        rejected = next(p for p in d.products if not p.selected)
        self.assertIn("quasi-égalité", rejected.explanation)

    def test_lower_coverage_is_mentioned(self):
        prof = profile(objectives=("increase_sales", "increase_engagement"),
                       objective_weights={"increase_sales": 1, "increase_engagement": 1})
        items = [item(A, "Sac rose", 2.0, 3.0, 9.0, 5, 10.0, 250.0),
                 item(B, "Sac noir", 1.0, 2.0, 8.0, 5, None, 450.0),
                 item(C, "Sac beige", 0.5, 1.0, 2.0, 5, 3.0, 300.0)]
        d, _, _ = diagnose(prof, items)
        product_b = next(p for p in d.products if p.product_id == B)
        self.assertIn("données moins complètes", product_b.explanation)

    def test_strengths_are_relative_and_need_a_comparison(self):
        d, _, _ = diagnose()
        for product in d.products:
            for obs in product.strengths + product.weaknesses:
                self.assertIn("parmi les produits comparés", obs.statement)
                self.assertEqual(obs.basis, "calculated")
        single, _, _ = diagnose(items=[item(A, "Sac rose", 2.0, 3.0, 9.0, 5, 10.0, 250.0)])
        self.assertEqual(single.products[0].strengths + single.products[0].weaknesses, ())


class RiskAndOpportunityTests(unittest.TestCase):

    def ids(self, observations):
        return {o.id for o in observations}

    def test_ready_product_is_an_opportunity(self):
        d, _, _ = diagnose()
        self.assertIn(f"opportunity.{A}.ready", self.ids(d.opportunities))

    def test_missing_stock_price_and_name_are_risks(self):
        items = [item(C, f"Produit {C}", 2.0, 3.0, 9.0, None, None, 49.9),
                 item(B, "Sac noir", 1.0, 2.0, 8.0, 5, None, 450.0)]
        d, _, _ = diagnose(items=items)
        risks = self.ids(d.risks)
        for field in ("stock", "price", "name"):
            self.assertIn(f"risk.{C}.{field}", risks)
        self.assertNotIn(f"opportunity.{C}.ready", self.ids(d.opportunities))

    def test_stock_below_projection_is_a_risk(self):
        d, _, _ = diagnose(items=[item(A, "Sac rose", 5.0, 3.0, 9.0, 2, None, 250.0)])
        self.assertIn(f"risk.{A}.stock_below_projection", self.ids(d.risks))

    def test_low_volume_trend_is_flagged(self):
        d, _, _ = diagnose(items=[item(A, "Sac rose", 1.0, 1.0, 2.0, 5, None, 250.0)])
        self.assertIn(f"risk.{A}.low_volume_trend", self.ids(d.risks))
        d, _, _ = diagnose(items=[item(A, "Sac rose", 1.0, 3.0, 9.0, 5, None, 250.0)])
        self.assertNotIn(f"risk.{A}.low_volume_trend", self.ids(d.risks))

    def test_no_eligible_product(self):
        d, _, _ = diagnose(items=[item(A, "Sac rose", 2.0, 3.0, 9.0, 0, None, 250.0)])
        self.assertIsNone(d.selected_product_id)
        self.assertIn("risk.no_eligible_product", self.ids(d.risks))
        self.assertEqual(d.readiness.level, "insufficient")

    def test_audience_assumption_or_absence(self):
        d, _, _ = diagnose()
        self.assertIn("risk.audience_assumption", self.ids(d.risks))
        d, _, _ = diagnose(profile(target_customers=None))
        self.assertIn("risk.audience_missing", self.ids(d.risks))

    def test_clear_stock_highlights_the_largest_declared_stock(self):
        prof = profile(objectives=("clear_stock",), objective_weights={"clear_stock": 1})
        d, _, _ = diagnose(prof)
        self.assertIn(f"opportunity.{A}.stock", self.ids(d.opportunities))

    def test_unused_priority_channel_is_an_assumption(self):
        d, _, _ = diagnose()
        channel = [o for o in d.opportunities if o.id.startswith("opportunity.channel.")]
        self.assertTrue(channel)
        self.assertTrue(all(o.basis == "assumption" for o in channel))
        d, _, _ = diagnose(channels=False)
        self.assertFalse([o for o in d.opportunities if o.id.startswith("opportunity.channel.")])


class ReadinessTests(unittest.TestCase):

    def test_simulated_sales_objective_limits_readiness(self):
        d, _, _ = diagnose()
        self.assertEqual(d.readiness.level, "limited")
        self.assertIn("demande issue d'une simulation, sans ventes réelles de la boutique",
                      d.readiness.limiting)

    def test_complete_engagement_case_is_sufficient(self):
        prof = profile(objectives=("increase_engagement",),
                       objective_weights={"increase_engagement": 1},
                       target_customers_basis="customer_data")
        d, _, _ = diagnose(prof, [item(A, "Sac rose", 2.0, 3.0, 9.0, 12, 10.0, 250.0),
                                  item(B, "Sac noir", 1.0, 2.0, 8.0, 5, 2.0, 450.0)])
        self.assertEqual(d.readiness.level, "sufficient")
        self.assertEqual(d.readiness.limiting, ())

    def test_unconfirmed_price_limits_readiness(self):
        d, _, _ = diagnose(history={})
        self.assertIn("prix du produit retenu non confirmé en MAD", d.readiness.limiting)

    def test_level_must_match_reasons(self):
        with self.assertRaises(ValidationError):
            Readiness(level="sufficient", blocking=(), limiting=("x",))


class ContractTests(unittest.TestCase):

    def test_context_must_describe_every_ranked_product(self):
        prof = profile()
        items = default_items()
        ctx = build_context(prof, items[:1], simulation_week="2018-06-16", historical_prices={})
        with self.assertRaises(ValueError):
            build_diagnosis(ctx, rank_products(items, prof))

    def test_json_round_trip_and_frozen(self):
        d, _, _ = diagnose()
        self.assertEqual(Diagnosis.model_validate_json(d.model_dump_json()), d)
        data = json.loads(d.model_dump_json())
        data["confidence"] = 0.9
        with self.assertRaises(ValidationError):
            Diagnosis.model_validate_json(json.dumps(data))
        with self.assertRaises(ValidationError):
            d.selected_product_id = "x"

    def test_data_quality_counts_match_the_context(self):
        d, ctx, _ = diagnose()
        q = d.data_quality
        self.assertEqual((q.products_analysed, q.eligible_products), (3, 3))
        self.assertEqual((q.stock_known, q.price_confirmed, q.engagement_known,
                          q.commercial_name_known), (2, 2, 2, 2))
        self.assertEqual(sum(q.evidence_by_kind.values()), len(ctx.evidence))
        self.assertEqual(q.missing_items, len(ctx.missing))


if __name__ == "__main__":
    unittest.main()
