"""J3: measurement plan without invented targets, budgets or rates."""

import json
import re
import unittest
from datetime import datetime, timezone

from pydantic import ValidationError

from strategy.brief import build_campaign_brief
from strategy.channels import select_channels
from strategy.context import build_context
from strategy.models import BusinessProfile, ProductCandidate
from strategy.planning import Baseline, MeasurementPlan, build_measurement_plan, channel_role
from strategy.scoring import rank_products

A, B = "a" * 32, "b" * 32
ALL_OBJECTIVES = dict(
    objectives=("increase_sales", "clear_stock", "increase_engagement"),
    objective_weights={"increase_sales": 2, "clear_stock": 1, "increase_engagement": 1},
)


def profile(**values):
    base = dict(
        business_name="Boutique Démo", objectives=("increase_sales",),
        objective_weights={"increase_sales": 5}, budget_mad=2000.0, available_minutes=450,
        city="Rabat", business_type="fashion", available_channels=("instagram",),
        target_customers="Jeunes femmes actives", has_physical_store=False,
        has_customer_contacts=False,
    )
    base.update(values)
    return BusinessProfile(**base)


def items(stock_a=12, engagement_a=10.0, stock_b=5):
    return [ProductCandidate(A, "Sac rose", 2.0, 3.0, 9.0, stock_a, engagement_a, 250.0),
            ProductCandidate(B, "Sac noir", 1.0, 2.0, 8.0, stock_b, 2.0, 450.0)]


def plan(prof=None, products=None, channels=True):
    prof = prof or profile()
    products = products or items()
    ctx = build_context(prof, products, simulation_week="2018-06-16",
                        historical_prices={A: 49.0, B: 89.9})
    result = rank_products(products, prof)
    selection = select_channels(prof) if channels else None
    return build_measurement_plan(ctx, result, selection), ctx, result


class KPITests(unittest.TestCase):

    def test_kpis_follow_the_declared_objectives(self):
        self.assertEqual([k.id for k in plan()[0].kpis], ["sales.info_requests", "sales.units_sold"])
        ids = [k.id for k in plan(profile(**ALL_OBJECTIVES))[0].kpis]
        self.assertEqual(ids, ["sales.info_requests", "sales.units_sold", "stock.units_cleared",
                               "engagement.rate"])

    def test_no_target_is_ever_set(self):
        for prof in (profile(), profile(**ALL_OBJECTIVES)):
            for kpi in plan(prof)[0].kpis:
                with self.subTest(kpi=kpi.id):
                    self.assertEqual(kpi.target_status, "not_set")
                    self.assertIn("Aucun objectif chiffré", kpi.target_rule)
                    self.assertTrue(kpi.data_to_collect)

    def test_no_invented_numbers_rates_or_money(self):
        measurement, _, _ = plan(profile(**ALL_OBJECTIVES))
        text = json.dumps(measurement.model_dump(mode="json"), ensure_ascii=False)
        self.assertIsNone(re.search(r"chiffre d'affaires|revenu|conversion|ROI|\+\s?\d+\s?%", text,
                                    re.IGNORECASE))
        amounts = {float(m) for m in re.findall(r"(\d+(?:\.\d+)?)\s?MAD", text)}
        self.assertTrue(amounts <= {2000.0, 0.0}, amounts)

    def test_baselines_come_only_from_evidence(self):
        measurement, ctx, _ = plan(profile(**ALL_OBJECTIVES))
        for kpi in measurement.kpis:
            with self.subTest(kpi=kpi.id):
                if kpi.baseline.status == "available":
                    for evidence_id in kpi.baseline.evidence_ids:
                        self.assertNotEqual(ctx.get(evidence_id).kind, "simulated")
                        self.assertEqual(ctx.get(evidence_id).value, kpi.baseline.value)
        by_id = {k.id: k for k in measurement.kpis}
        self.assertEqual(by_id["stock.units_cleared"].baseline.value, 12)
        self.assertEqual(by_id["engagement.rate"].baseline.value, 10.0)
        self.assertEqual(by_id["sales.units_sold"].baseline.status, "to_establish")
        self.assertIn("simulation Olist", by_id["sales.units_sold"].baseline.note)

    def test_unknown_data_gives_no_baseline(self):
        prof = profile(**ALL_OBJECTIVES)
        measurement, ctx, _ = plan(prof, items(stock_a=None, engagement_a=None, stock_b=None))
        by_id = {k.id: k for k in measurement.kpis}
        stock = by_id["stock.units_cleared"].baseline
        self.assertEqual((stock.status, stock.value), ("unavailable", None))
        self.assertTrue(stock.missing_ids)
        engagement = by_id["engagement.rate"].baseline
        self.assertEqual((engagement.status, engagement.value), ("to_establish", None))
        known = {m.id for m in ctx.missing}
        for kpi in measurement.kpis:
            self.assertTrue(set(kpi.baseline.missing_ids) <= known)

    def test_everything_sold_out_gives_a_follow_up_kpi_only(self):
        measurement, _, _ = plan(products=items(stock_a=0, stock_b=0))
        self.assertIsNone(measurement.product_id)
        self.assertEqual([k.id for k in measurement.kpis], ["follow_up.requests"])
        self.assertNotIn("review.stock_out", [r.id for r in measurement.review_conditions])

    def test_no_product_gives_no_kpi(self):
        prof = profile()
        ctx = build_context(prof, [], simulation_week="2018-06-16", historical_prices={})
        measurement = build_measurement_plan(ctx, rank_products([], prof))
        self.assertIsNone(measurement.product_id)
        self.assertEqual(measurement.kpis, ())
        self.assertNotIn("review.stock_out", [r.id for r in measurement.review_conditions])

    def test_available_baseline_requires_value_and_evidence(self):
        with self.assertRaises(ValidationError):
            Baseline(status="available", unit="u", note="x")
        with self.assertRaises(ValidationError):
            Baseline(status="to_establish", value=3, unit="u", note="x")


class ReviewTests(unittest.TestCase):

    def test_standard_review_conditions(self):
        ids = [r.id for r in plan()[0].review_conditions]
        for expected in ("review.stock_out", "review.end_of_week", "review.catalogue_update",
                         "review.profile_update", "review.real_sales"):
            self.assertIn(expected, ids)
        self.assertNotIn("review.stock_unknown", ids)
        self.assertNotIn("review.price_unconfirmed", ids)

    def test_missing_stock_and_price_add_reviews(self):
        prof = profile()
        products = [ProductCandidate(A, "Sac rose", 2.0, 3.0, 9.0, None, None, 49.0)]
        ctx = build_context(prof, products, simulation_week="2018-06-16",
                            historical_prices={A: 49.0})
        measurement = build_measurement_plan(ctx, rank_products(products, prof))
        ids = {r.id: r for r in measurement.review_conditions}
        self.assertIn("review.stock_unknown", ids)
        self.assertIn("review.price_unconfirmed", ids)
        known = {m.id for m in ctx.missing}
        for review in measurement.review_conditions:
            self.assertTrue(set(review.missing_ids) <= known)
            for evidence_id in review.evidence_ids:
                self.assertTrue(ctx.has(evidence_id))


class ChannelAndResourceTests(unittest.TestCase):

    def test_channel_roles_restate_the_channel_engine(self):
        measurement, _, _ = plan()
        selection = {r.channel_id: r for r in select_channels(profile()).recommendations}
        self.assertEqual([r.channel_id for r in measurement.channel_roles], list(selection))
        for role in measurement.channel_roles:
            self.assertEqual(role.level, selection[role.channel_id].level)
            self.assertEqual(role.weekly_minutes_estimate,
                             tuple(selection[role.channel_id].weekly_minutes_estimate))
        self.assertEqual([r.role for r in measurement.channel_roles].count("executed"), 1)

    def test_channel_roles_match_the_campaign_brief(self):
        prof = profile()
        products = items()
        result = rank_products(products, prof)
        selection = select_channels(prof)
        score = result.recommended_product
        brief = build_campaign_brief(
            profile=prof, strategy=result, product_score=score,
            candidate=next(p for p in products if p.product_id == score.product_id),
            channels=selection, simulation_week="2018-06-16", language="fr",
            generated_at=datetime(2026, 12, 22, tzinfo=timezone.utc))
        self.assertEqual({c.channel_id: c.role for c in brief.channels},
                         {r.channel_id: channel_role(r.channel_id, r.level)
                          for r in selection.recommendations})

    def test_time_figures_only_restate_declared_time_and_estimates(self):
        measurement, _, _ = plan()
        time = measurement.time_allocation
        self.assertEqual(time.weekly_minutes_available, 450)
        self.assertTrue(time.executed_channel_fits)
        self.assertIn("hypothèses", time.note)
        short, _, _ = plan(profile(available_minutes=30))
        self.assertFalse(short.time_allocation.executed_channel_fits)

    def test_without_channels_no_roles_or_time(self):
        measurement, _, _ = plan(channels=False)
        self.assertEqual(measurement.channel_roles, ())
        self.assertIsNone(measurement.time_allocation)

    def test_budget_is_reported_but_never_allocated(self):
        budget = plan()[0].budget
        self.assertEqual((budget.declared_mad, budget.campaign_mad, budget.allocation_status),
                         (2000.0, 0.0, "not_available"))


class ContractTests(unittest.TestCase):

    def test_json_round_trip_and_strictness(self):
        measurement, _, _ = plan(profile(**ALL_OBJECTIVES))
        self.assertEqual(MeasurementPlan.model_validate_json(measurement.model_dump_json()),
                         measurement)
        data = json.loads(measurement.model_dump_json())
        data["kpis"][0]["target_status"] = "set"
        with self.assertRaises(ValidationError):
            MeasurementPlan.model_validate_json(json.dumps(data))
        data = json.loads(measurement.model_dump_json())
        data["kpis"][0]["target"] = 100
        with self.assertRaises(ValidationError):
            MeasurementPlan.model_validate_json(json.dumps(data))

    def test_selected_product_must_be_in_the_context(self):
        prof = profile()
        products = items()
        ctx = build_context(prof, products[1:], simulation_week="2018-06-16", historical_prices={})
        with self.assertRaises(ValueError):
            build_measurement_plan(ctx, rank_products(products, prof))


if __name__ == "__main__":
    unittest.main()
