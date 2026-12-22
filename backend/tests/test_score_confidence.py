"""Score vs confidence: the neutral value 50 is kept for missing data (decision of
22/12/2026); the reliability of each score is reported separately, and missing,
unavailable and invalid values stay distinct. Scores do not change.

Temporary databases only; no model, no LLM.
"""

import gc
import json
import shutil
import sqlite3
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

import business_data
from strategy import storage
from strategy.adapters import predictions_to_candidates
from strategy.diagnosis import LOW_COVERAGE, confidence_level
from strategy.pipeline import run_strategy
from strategy.profile import profile_to_dict
from strategy.service import analyze_business
from strategy.sources import missing_reasons, request_from_snapshot
from tests import test_strategy_lab_app as page
from tests.test_app_regressions import saved
from tests.test_strategy_consistency import A, B, C, WEEK, profile, row, simulate
from tests.test_strategy_lab_app import Recorder

import strategy_lab_ui as lab

ALL = ("increase_sales", "clear_stock", "increase_engagement")


def insta(pid, name, stock, views, likes=0):
    return {**row(pid, name, stock), "instagram_views": views, "instagram_likes": likes,
            "instagram_comments": 0, "instagram_shares": 0}


class Base(unittest.TestCase):

    def make_db(self, rows, objectives=ALL):
        folder = Path(tempfile.mkdtemp())

        def cleanup():
            gc.collect()
            shutil.rmtree(folder, ignore_errors=True)

        self.addCleanup(cleanup)
        path = folder / "shop.db"
        storage.init_db(path)
        storage.save_profile(profile_to_dict(profile(objectives)), path)
        storage.save_inventory(rows, path)
        gc.collect()
        return path

    def corrupt(self, path, sql, *args):  # A value written by another tool
        connection = sqlite3.connect(path)
        try:
            connection.execute(sql, args)
            connection.commit()
        finally:
            connection.close()

    def run_db(self, path):
        candidates = predictions_to_candidates(simulate(WEEK), category="fashion_bags_accessories")
        request, _ = request_from_snapshot(
            business_data.read_business_snapshot(path), candidates, simulation_week=WEEK,
            historical_prices={c.product_id: c.price for c in candidates})
        return run_strategy(request)

    def mixed_db(self):
        # A: Instagram measured; B: statistics with 0 view; C: invalid saved stock.
        path = self.make_db([insta(A, "Sac rose", 5, 100, 6), insta(B, "Sac noir", 8, 0),
                             insta(C, "Sac vert", 3, 100, 2)])
        self.corrupt(path, "UPDATE product_inventory SET stock_quantity = -3 WHERE product_id = ?", C)
        return path


class ConfidenceLevelTests(unittest.TestCase):

    def test_levels_follow_coverage_only(self):
        self.assertEqual(confidence_level(1.0), "high")
        self.assertEqual(confidence_level(LOW_COVERAGE), "medium")
        self.assertEqual(confidence_level(LOW_COVERAGE - 0.01), "low")
        self.assertEqual(confidence_level(0.0), "none")


class ScoresUnchangedTests(Base):

    def test_annotations_never_change_scores_or_ranking(self):
        run = self.run_db(self.mixed_db())
        plain = run_strategy(replace(run.request, data_status={}))
        self.assertEqual(run.result, plain.result)  # same scores, weights, order
        key = lambda d: [(p.product_id, p.strategic_score, p.data_coverage, p.rank,
                          [(c.criterion, c.value_used, c.weight, c.contribution)
                           for c in p.contributions]) for p in d.products]
        self.assertEqual(key(run.diagnosis), key(plain.diagnosis))

    def test_missing_data_still_uses_the_neutral_value(self):
        run = self.run_db(self.mixed_db())
        for product in run.diagnosis.products:
            for c in product.contributions:
                if c.status == "missing":
                    self.assertEqual(c.value_used, 50.0)


class DistinctReasonsTests(Base):

    def test_not_provided_unavailable_and_invalid_stay_distinct(self):
        path = self.mixed_db()
        reasons = missing_reasons(business_data.read_business_snapshot(path))
        self.assertEqual(reasons[B], {"engagement": "unavailable"})
        self.assertEqual(reasons[C], {"stock": "invalid", "price": "invalid", "engagement": "invalid"})
        self.assertNotIn(A, reasons)
        run = self.run_db(path)
        missing = {(m.subject, m.field): m for m in run.context.missing}
        self.assertEqual(missing[(B, "engagement")].reason, "unavailable")
        self.assertIn("0 vue", missing[(B, "engagement")].statement)
        self.assertEqual(missing[(C, "stock")].reason, "invalid")
        self.assertIn("invalide", missing[(C, "stock")].statement)
        self.assertEqual(missing[(C, "engagement")].reason, "invalid")
        self.assertEqual(missing[(C, "price")].reason, "invalid")  # A, B: price confirmed
        by_id = {p.product_id: p for p in run.diagnosis.products}
        engagement = {pid: next(c for c in by_id[pid].contributions if c.criterion == "engagement")
                      for pid in (A, B, C)}
        self.assertEqual([engagement[pid].missing_reason for pid in (A, B, C)],
                         [None, "unavailable", "invalid"])

    def test_unsaved_product_is_not_provided_and_missing_forecast_unavailable(self):
        run = self.run_db(self.make_db([insta(A, "Sac rose", 5, 100, 6)]))
        missing = {(m.subject, m.field): m.reason for m in run.context.missing}
        self.assertEqual(missing[(B, "stock")], "not_provided")
        self.assertEqual(missing[(B, "engagement")], "not_provided")
        self.assertTrue(all(m.reason == "unavailable" for m in run.context.missing
                            if m.field == "projection"))


class VisibilityTests(Base):

    def test_report_and_service_json_expose_coverage_and_confidence(self):
        path = self.mixed_db()
        response = analyze_business({}, db_path=path, simulate=simulate)
        data = json.loads(response.model_dump_json())
        products = data["report"]["diagnosis"]["products"]
        for p in products:
            self.assertIn(p["confidence"], ("high", "medium", "low", "none"))
            self.assertEqual(p["confidence"], confidence_level(p["data_coverage"]))
            self.assertIn("data_status", p)
        reasons = {m["reason"] for m in data["report"]["context"]["missing"]}
        self.assertEqual(reasons, {"not_provided", "unavailable", "invalid"})

    def test_a_partial_score_is_flagged_where_it_is_shown(self):
        run = self.run_db(self.mixed_db())
        retained = next(p for p in run.diagnosis.products if p.selected)
        self.assertNotEqual(retained.confidence, "high")
        recorder = Recorder()
        lab.render_strategy_lab(recorder, lab.LabResult(run))
        text = recorder.text()
        self.assertIn("· à confirmer (fiabilité", text)
        self.assertIn("ce score repose sur des données incomplètes", text)
        self.assertIn("indisponible (50 neutre)", text)
        self.assertIn("valeur invalide ignorée (50 neutre)", text)

    def test_complete_score_is_not_flagged(self):
        path = self.make_db([insta(A, "Sac rose", 5, 100, 6), insta(B, "Sac noir", 8, 100, 3),
                             insta(C, "Sac vert", 3, 100, 2)])
        run = self.run_db(path)
        self.assertTrue(all(p.confidence == "high" for p in run.diagnosis.products))
        recorder = Recorder()
        lab.render_strategy_lab(recorder, lab.LabResult(run))
        self.assertNotIn("à confirmer", recorder.text())
        self.assertNotIn("données incomplètes", recorder.text())

    def test_llm_and_campaign_carry_the_python_confidence(self):
        from strategy.campaign_service import generate_strategy_campaign
        from strategy import insights as ins
        from tests.test_strategy_insights import FakeLLM, good_draft
        run = self.run_db(self.mixed_db())
        facts = ins.build_insights_input(run)
        self.assertEqual({p["product_id"]: p["confidence"] for p in facts["products"]},
                         {p.product_id: p.confidence for p in run.diagnosis.products})
        outcome = ins.generate_insights(run, FakeLLM(good_draft(facts)))
        self.assertEqual(outcome.status, "generated", outcome.issues)
        self.assertEqual({p.product_id: p.confidence for p in outcome.insights.products},
                         {p.product_id: p.confidence for p in run.diagnosis.products})
        campaign = generate_strategy_campaign(run, None, generator=_no_call)
        self.assertEqual(campaign.product_confidence,
                         next(p.confidence for p in run.diagnosis.products
                              if p.product_id == run.presented_product_id))


def _no_call(*args, **kwargs):
    raise TimeoutError("not called in this test")


class StreamlitTests(unittest.TestCase):

    setUp = page.StrategyLabPageTests.setUp
    setUp_base = page.StrategyLabPageTests.setUp_base
    click = page.StrategyLabPageTests.click
    analyse = page.StrategyLabPageTests.analyse
    save_default_profile = page.StrategyLabPageTests.save_default_profile

    def test_recommended_product_shows_its_reliability(self):
        self.save_default_profile()
        # A is recommended (most stock, highest demand) without Instagram statistics,
        # B is measured: A's score is partial (2 of 3 criteria, 66.7 % < 67 %).
        self.store = {"A": saved("A", 30), "B": saved("B", 12, (100, 5, 0, 0))}
        at = self.analyse()
        self.assertTrue(any(w.value.startswith("Fiabilité du score : faible")
                            for w in at.warning), [w.value for w in at.warning])
        self.assertTrue(any("à confirmer (fiabilité faible)" in m.value for m in at.markdown))
        # Without any Instagram statistics, engagement is not evaluable for anyone:
        # every remaining criterion is measured and the score is fully supported.
        self.store = {"A": saved("A", 12), "B": saved("B", 30)}
        at = self.analyse()
        self.assertTrue(any(c.value.startswith("Fiabilité du score : élevée") for c in at.caption))
        self.assertFalse(any(w.value.startswith("Fiabilité du score") for w in at.warning))


if __name__ == "__main__":
    unittest.main()
