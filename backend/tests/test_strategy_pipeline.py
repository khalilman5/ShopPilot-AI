"""J4a: headless pipeline that only chains the existing modules."""

import json
import subprocess
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

from pydantic import ValidationError

from strategy.brief import build_campaign_brief
from strategy.channels import select_channels
from strategy.context import build_context
from strategy.diagnosis import build_diagnosis
from strategy.models import BusinessProfile, ProductCandidate
from strategy.pipeline import (
    StrategyInputError,
    StrategyReport,
    StrategyRequest,
    run_strategy,
    run_strategy_report,
)
from strategy.planning import build_measurement_plan
from strategy.scoring import rank_products
from test_gemini import APPEL_INFO, Campagne, prix_confirme_mad

ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 12, 22, 15, 30, tzinfo=timezone.utc)
A, B = "a" * 32, "b" * 32
HISTORY = {A: 49.0, B: 89.9}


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


def items(stock_a=12, stock_b=5):
    return (ProductCandidate(A, "Sac rose", 2.0, 3.0, 9.0, stock_a, 10.0, 250.0),
            ProductCandidate(B, "Sac noir", 1.0, 2.0, 8.0, stock_b, 2.0, 450.0))


def campaign():
    actions = [("reel", "Filmer le sac porté à l'épaule.", 60),
               ("autre", "Publier une photo du sac sur le fil.", 30),
               ("story", "Publier une Story avec un sondage sur le style.", 45),
               ("autre", "Répondre aux commentaires reçus.", 30),
               ("autre", "Partager une question ouverte en Story.", 45),
               ("autre", "Publier un récapitulatif du produit.", 30),
               ("autre", "Compter les comptes qui envoient INFO.", 60)]
    return Campagne.model_validate({
        "plan": [{"jour": d, "format": f, "action": a, "minutes": m, "cout_mad": 0}
                 for d, (f, a, m) in enumerate(actions, start=1)],
        "legende_reel": "Le sac du jour.\n\n" + APPEL_INFO["fr"],
        "texte_story": "Une question ?\n\n" + APPEL_INFO["fr"], "suivi_dm": "Compter INFO."})


def request(**values):
    base = dict(profile=profile(), candidates=items(), simulation_week="2018-06-16",
                historical_prices=HISTORY, generated_at=NOW)
    base.update(values)
    return StrategyRequest(**base)


class OrchestrationTests(unittest.TestCase):

    def test_pipeline_equals_the_existing_modules_called_directly(self):
        req = request(campaign=campaign(), campaign_product_id=A)
        run = run_strategy(req)
        prof, products = req.profile, req.candidates
        result = rank_products(products, prof)
        channels = select_channels(prof)
        ctx = build_context(prof, products, simulation_week="2018-06-16",
                            historical_prices=HISTORY)
        self.assertEqual(run.result, result)
        self.assertEqual(run.channels, channels)
        self.assertEqual(run.context, ctx)
        self.assertEqual(run.diagnosis, build_diagnosis(ctx, result, channels))
        self.assertEqual(run.plan, build_measurement_plan(ctx, result, channels))
        expected_brief = build_campaign_brief(
            profile=prof, strategy=result, product_score=result.recommended_product,
            candidate=products[0], channels=channels, simulation_week="2018-06-16",
            language="fr", price_mad=prix_confirme_mad(250.0, HISTORY[A]), campaign=req.campaign,
            generated_at=NOW)
        self.assertEqual(run.brief, expected_brief)
        self.assertEqual(run.brief.status, "complete")

    def test_presented_product_and_price_follow_the_application_rules(self):
        run = run_strategy(request())
        self.assertEqual(run.presented_product_id, run.result.recommended_product.product_id)
        self.assertEqual(run.brief.product.price.amount, 250.0)
        unconfirmed = run_strategy(request(historical_prices={}))
        self.assertIsNone(unconfirmed.brief.product.price)  # same as prix_confirme_mad

    def test_language_defaults_to_the_profile(self):
        self.assertEqual(run_strategy(request()).language, "fr")
        self.assertEqual(run_strategy(request(profile=profile(preferred_language="ary"))).language,
                         "ary")
        self.assertEqual(run_strategy(request(language="ary")).brief.language, "ary")

    def test_without_campaign_the_brief_is_strategy_only(self):
        self.assertEqual(run_strategy(request()).brief.status, "strategy_only")


class EdgeCaseTests(unittest.TestCase):

    def test_empty_product_list(self):
        run = run_strategy(request(candidates=()))
        self.assertIsNone(run.presented_product_id)
        self.assertIsNone(run.brief)
        self.assertEqual(run.diagnosis.readiness.level, "insufficient")
        self.assertEqual(run.plan.kpis, ())  # no follow-up KPI without any product
        report = run.report()
        self.assertIsNone(report.brief)
        self.assertEqual(StrategyReport.from_json(report.to_json()), report)

    def test_partial_stockout_recommends_an_eligible_product(self):
        run = run_strategy(request(candidates=items(stock_a=0)))
        self.assertEqual(run.presented_product_id, B)
        self.assertTrue(run.brief.product.eligible_for_promotion)

    def test_full_stockout_presents_the_followed_product(self):
        run = run_strategy(request(candidates=items(stock_a=0, stock_b=0)))
        self.assertIsNone(run.diagnosis.selected_product_id)
        self.assertEqual(run.presented_product_id, run.result.ranked_products[0].product_id)
        self.assertFalse(run.brief.product.eligible_for_promotion)
        self.assertEqual(run.brief.status, "strategy_only")
        self.assertEqual([k.id for k in run.plan.kpis], ["follow_up.requests"])
        with_campaign = run_strategy(request(candidates=items(stock_a=0, stock_b=0),
                                             campaign=campaign(),
                                             campaign_product_id=run.presented_product_id))
        self.assertEqual(with_campaign.brief.status, "follow_up_only")
        self.assertEqual(with_campaign.brief.content, ())

    def test_campaign_for_another_product_is_refused(self):
        with self.assertRaises(StrategyInputError) as caught:
            run_strategy(request(campaign=campaign(), campaign_product_id=B))
        self.assertEqual(caught.exception.field, "campaign_product_id")
        with self.assertRaises(StrategyInputError):
            run_strategy(request(candidates=(), campaign=campaign(), campaign_product_id=A))

    def test_stale_campaign_after_a_stock_change_is_refused(self):
        # Generated for A; A then sold out, so B is presented.
        with self.assertRaises(StrategyInputError):
            run_strategy(request(candidates=items(stock_a=0), campaign=campaign(),
                                 campaign_product_id=A))


class InputValidationTests(unittest.TestCase):

    def refuse(self, field, **values):
        with self.assertRaises(StrategyInputError) as caught:
            request(**values)
        self.assertEqual(caught.exception.field, field)

    def test_invalid_inputs_are_refused_with_the_field(self):
        self.refuse("profile", profile={"business_name": "x"})
        self.refuse("candidates", candidates=items() + items()[:1])
        self.refuse("candidates", candidates=({"product_id": A},))
        self.refuse("candidates", candidates="A")
        self.refuse("simulation_week", simulation_week="16/06/2018")
        self.refuse("simulation_week", simulation_week=20180616)
        self.refuse("historical_prices", historical_prices=[49.0])
        self.refuse("language", language="en")
        self.refuse("generated_at", generated_at=datetime(2026, 12, 22))
        self.refuse("campaign_product_id", campaign=campaign())
        self.refuse("campaign_product_id", campaign_product_id=A)
        self.refuse("campaign", campaign=object(), campaign_product_id=A)

    def test_run_requires_a_request(self):
        with self.assertRaises(StrategyInputError):
            run_strategy({"profile": profile()})

    def test_request_is_immutable(self):
        req = request()
        with self.assertRaises(Exception):
            req.simulation_week = "2018-06-23"


class SerialisationTests(unittest.TestCase):

    def test_same_input_gives_identical_json(self):
        first = run_strategy_report(request(campaign=campaign(), campaign_product_id=A)).to_json()
        second = run_strategy_report(request(campaign=campaign(), campaign_product_id=A)).to_json()
        self.assertEqual(first, second)

    def test_identifier_ignores_creation_time_only(self):
        first = run_strategy_report(request())
        later = run_strategy_report(request(generated_at=datetime(2027, 1, 1, tzinfo=timezone.utc)))
        self.assertEqual(first.report_id, later.report_id)
        self.assertNotEqual(first.to_json(), later.to_json())
        other = run_strategy_report(request(candidates=items(stock_a=3)))
        self.assertNotEqual(other.report_id, first.report_id)

    def test_round_trip_and_tampering(self):
        report = run_strategy_report(request(campaign=campaign(), campaign_product_id=A))
        self.assertEqual(StrategyReport.from_json(report.to_json()), report)
        data = json.loads(report.to_json())
        data["presented_product_id"] = B
        with self.assertRaises(ValidationError):
            StrategyReport.model_validate_json(json.dumps(data))
        data = json.loads(report.to_json())
        data["context"]["simulation_week"] = "2018-06-23"
        with self.assertRaises(ValidationError):
            StrategyReport.model_validate_json(json.dumps(data))
        data = json.loads(report.to_json())
        data["extra"] = 1
        with self.assertRaises(ValidationError):
            StrategyReport.model_validate_json(json.dumps(data))


class IndependenceTests(unittest.TestCase):

    def test_pipeline_imports_no_ui_llm_storage_or_simulation(self):
        code = ("import sys; import strategy.pipeline; "
                "bad = [m for m in ('streamlit', 'google', 'test_gemini', 'test_inference', "
                "'strategy.storage', 'sqlite3', 'lightgbm') if m in sys.modules]; print(bad)")
        output = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True,
                                text=True, check=True).stdout.strip()
        self.assertEqual(output, "[]")


if __name__ == "__main__":
    unittest.main()
