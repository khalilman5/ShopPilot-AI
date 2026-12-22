"""Defects 3, 4 and 5 end to end: eligibility, saved inventory and objectives are the
same in the core, the pipeline, the service, the API and the Streamlit page.

Temporary databases written with the application's storage functions; fake Olist
simulation; data/shoppilot.db is never used.
"""

import gc
import json
import shutil
import tempfile
import unittest
from pathlib import Path

import pandas as pd

import business_data
from strategy import storage
from strategy.adapters import predictions_to_candidates
from strategy.insights import build_insights_input
from strategy.models import BusinessProfile
from strategy.pipeline import run_strategy
from strategy.profile import profile_to_dict
from strategy.service import analyze_business, generate_campaign
from strategy.sources import request_from_snapshot
from tests import test_strategy_lab_app as page
from tests.test_app_regressions import saved

A, B, C = "a" * 32, "b" * 32, "c" * 32
WEEK = "2018-06-16"


def simulate(week, units=(8.0, 2.0, 5.0)):
    return pd.DataFrame({
        "predicted_units_sold_next_7_days": list(units),
        "units_sold_last_7_days": [5, 5, 5], "units_sold_last_30_days": [20, 20, 20],
        "price": [100.0, 200.0, 150.0],
        "product_category_name": ["fashion_bags_accessories"] * 3,
    }, index=[A, B, C])


def row(pid, name, stock):
    return {"product_id": pid, "name": name, "stock_quantity": stock, "price": 180.0,
            "category": "fashion_bags_accessories", "instagram_views": None,
            "instagram_likes": None, "instagram_comments": None, "instagram_shares": None}


def profile(objectives=("increase_sales",)):
    return BusinessProfile("Boutique", objectives=objectives,
                           objective_weights={o: 1.0 for o in objectives},
                           available_minutes=300)


class Base(unittest.TestCase):

    def make_db(self, prof=None, rows=()):
        folder = Path(tempfile.mkdtemp())

        def cleanup():
            gc.collect()
            shutil.rmtree(folder, ignore_errors=True)

        self.addCleanup(cleanup)
        path = folder / "shop.db"
        storage.init_db(path)
        storage.save_profile(profile_to_dict(prof or profile()), path)
        if rows:
            storage.save_inventory(list(rows), path)
        gc.collect()
        return path

    def run_from_db(self, path, frame=None):
        frame = simulate(WEEK) if frame is None else frame
        candidates = predictions_to_candidates(frame, category="fashion_bags_accessories")
        request, problems = request_from_snapshot(
            business_data.read_business_snapshot(path), candidates, simulation_week=WEEK,
            historical_prices={c.product_id: c.price for c in candidates})
        return run_strategy(request), problems

    def analyze(self, path, **request):
        return analyze_business(request, db_path=path, simulate=simulate)


class SavedInventoryTests(Base):
    """Defect 4: the saved inventory is in the first ranking, through the same code."""

    def test_first_ranking_uses_the_saved_stock(self):
        path = self.make_db(profile(("clear_stock",)),
                            [row(A, "Sac rose", 3), row(B, "Sac noir", 40)])
        run, problems = self.run_from_db(path)
        self.assertEqual(problems, ())
        stocks = {c.product_id: c.stock_quantity for c in run.request.candidates}
        self.assertEqual(stocks, {A: 3, B: 40, C: None})  # C unsaved: unknown, not zero
        self.assertEqual(run.result.ranked_products[0].product_id, B)  # most stock to clear
        evidence = {e.id: e.value for e in run.context.evidence}
        self.assertEqual((evidence[f"product.{A}.stock"], evidence[f"product.{B}.stock"]), (3, 40))
        self.assertNotIn(f"product.{C}.stock", evidence)
        # The service (used by the API) gives exactly the same report.
        service = self.analyze(path)
        self.assertEqual(service.report.report_id, run.report().report_id)

    def test_names_from_the_catalogue_are_used(self):
        path = self.make_db(rows=[row(A, "Sac rose", 3)])
        run, _ = self.run_from_db(path)
        self.assertEqual(next(c.name for c in run.request.candidates if c.product_id == A),
                         "Sac rose")


class ObjectiveTests(Base):
    """Defect 5: changing the objective changes the weights and the analysis."""

    def test_objective_change_recalculates(self):
        rows = [row(A, "Sac rose", 3), row(B, "Sac noir", 40)]
        sales = self.analyze(self.make_db(profile(("increase_sales",)), rows))
        stock = self.analyze(self.make_db(profile(("clear_stock",)), rows))
        self.assertNotEqual(sales.report.report_id, stock.report.report_id)
        self.assertEqual(sales.report.selected_product_id, A)  # highest simulated demand
        self.assertEqual(stock.report.selected_product_id, B)  # most stock
        weights = {c.criterion for c in sales.report.diagnosis.products[0].contributions}
        self.assertEqual(weights, {"demand", "trend"})
        self.assertEqual({c.criterion for c in stock.report.diagnosis.products[0].contributions},
                         {"stock"})

    def test_default_weights_are_equal(self):
        prof = BusinessProfile("Boutique")
        self.assertEqual(set(prof.objective_weights.values()), {1.0})
        path = self.make_db(prof, [row(A, "Sac rose", 3)])
        report = self.analyze(path).report
        weights = {}
        for c in report.diagnosis.products[0].contributions:
            weights[c.objective] = round(weights.get(c.objective, 0) + c.weight, 3)
        # No Instagram data at all: engagement cannot be evaluated, the two other
        # objectives share the weight equally.
        self.assertEqual(weights, {"increase_sales": 0.5, "clear_stock": 0.5})
        self.assertEqual(report.diagnosis.products[0].data_status, "complete")

    def test_a_report_from_the_previous_objective_is_stale(self):
        rows = [row(A, "Sac rose", 3), row(B, "Sac noir", 40)]
        path = self.make_db(profile(("increase_sales",)), rows)
        old = self.analyze(path).report.report_id
        storage.save_profile(profile_to_dict(profile(("clear_stock",))), path)
        gc.collect()
        response = generate_campaign({"expected_report_id": old}, db_path=path,
                                     simulate=simulate, gemini_client=None)
        self.assertEqual(response.error.code, "report_outdated")


class EligibilityPropagationTests(Base):
    """Defect 3: the no-eligible-product state is explicit everywhere."""

    def test_states(self):
        eligible = self.analyze(self.make_db(rows=[row(A, "Sac rose", 3)])).report
        self.assertEqual(eligible.promotion_status, "eligible_product")
        none = self.analyze(self.make_db(rows=[row(A, "Sac rose", 0), row(B, "Sac noir", 0),
                                               row(C, "Sac vert", 0)])).report
        self.assertEqual(none.promotion_status, "no_eligible_product")
        self.assertIsNone(none.selected_product_id)
        self.assertFalse(any(p.eligible_for_promotion or p.selected
                             for p in none.diagnosis.products))
        self.assertEqual(none.brief.status, "strategy_only")  # follow-up only, no promotion
        empty = analyze_business({}, db_path=self.make_db(),
                                 simulate=lambda w: simulate(w, (0.0, 0.0, 0.0))).report
        self.assertEqual((empty.promotion_status, empty.presented_product_id), ("no_products", None))
        unknown = self.analyze(self.make_db()).report  # nothing saved: stock unknown
        self.assertEqual(unknown.promotion_status, "eligible_product")
        json.loads(none.model_dump_json())

    def test_one_available_product_among_stock_outs(self):
        report = self.analyze(self.make_db(rows=[row(A, "Sac rose", 0), row(B, "Sac noir", 2),
                                                 row(C, "Sac vert", 0)])).report
        self.assertEqual(report.selected_product_id, B)
        self.assertEqual(report.presented_product_id, B)

    def test_inventory_changed_after_analysis(self):
        path = self.make_db(rows=[row(A, "Sac rose", 5), row(B, "Sac noir", 5)])
        before = self.analyze(path).report
        self.assertEqual(before.selected_product_id, A)
        storage.save_inventory([row(A, "Sac rose", 0)], path)
        gc.collect()
        after = self.analyze(path).report
        self.assertNotEqual(after.report_id, before.report_id)
        self.assertNotEqual(after.selected_product_id, A)  # the stock-out is never selected
        response = generate_campaign({"expected_report_id": before.report_id}, db_path=path,
                                     simulate=simulate, gemini_client=None)
        self.assertEqual(response.error.code, "report_outdated")

    def test_llm_facts_carry_the_python_eligibility(self):
        path = self.make_db(rows=[row(A, "Sac rose", 0), row(B, "Sac noir", 2)])
        run, _ = self.run_from_db(path)
        facts = build_insights_input(run)
        flags = {p["product_id"]: p["eligible_for_promotion"] for p in facts["products"]}
        self.assertEqual((flags[A], flags[B], flags[C]), (False, True, True))  # C: unknown stock
        self.assertEqual(facts["decisions"]["selected_product_id"], run.diagnosis.selected_product_id)
        self.assertNotEqual(facts["decisions"]["selected_product_id"], A)

    def test_missing_forecasts_are_not_zero_demand(self):
        frame = simulate(WEEK).assign(predicted_units_sold_next_7_days=[float("nan")] * 3)
        response = analyze_business({}, db_path=self.make_db(), simulate=lambda w: frame)
        self.assertEqual(response.status, "ok")
        self.assertEqual(response.report.promotion_status, "no_products")


class StreamlitTests(unittest.TestCase):
    """The page shows the same explicit state and the score breakdown."""

    setUp = page.StrategyLabPageTests.setUp
    setUp_base = page.StrategyLabPageTests.setUp_base
    click = page.StrategyLabPageTests.click
    analyse = page.StrategyLabPageTests.analyse
    save_default_profile = page.StrategyLabPageTests.save_default_profile
    page_text = page.StrategyLabPageTests.page_text

    def test_stock_out_banner_and_breakdown(self):
        self.save_default_profile()
        self.store = {"A": saved("A", 0), "B": saved("B", 0)}
        at = self.analyse()
        self.assertTrue(any("Aucun produit éligible à une promotion" in e.value for e in at.error))
        self.store = {"A": saved("A", 12), "B": saved("B", 30)}
        at = self.analyse()
        self.assertIn("| Critère | Note /100 | Poids | Contribution |", self.page_text(at))
        self.assertFalse(any("Aucun produit éligible à une promotion" in e.value for e in at.error))


if __name__ == "__main__":
    unittest.main()
