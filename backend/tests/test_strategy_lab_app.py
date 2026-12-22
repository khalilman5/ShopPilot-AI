"""J6: the Strategy Lab section reads saved data and shows the pipeline's own results.

The databases used here are temporary, written with the application's real storage
functions. data/shoppilot.db, the model and Gemini are never used.
"""

import gc
import logging
import shutil
import sys
import tempfile
import types
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

import pandas as pd

import business_data
import strategy_lab_ui as lab
from strategy import storage
from strategy.adapters import predictions_to_candidates
from strategy.models import BusinessProfile
from strategy.pipeline import StrategyInputError, run_strategy
from strategy.profile import profile_from_dict, profile_to_dict
from strategy.sources import request_from_snapshot
from tests import test_app_regressions as regressions
from tests.test_app_regressions import mock_predict_week, saved

from streamlit.testing.v1 import AppTest

# Captured before any test patches strategy.storage.
REAL_INIT, REAL_SAVE_PROFILE, REAL_SAVE_INVENTORY = (
    storage.init_db, storage.save_profile, storage.save_inventory)
REAL_READ = business_data.read_business_snapshot
WEEK = "2018-06-16"
CATEGORY = "fashion_bags_accessories"
PROFILE = BusinessProfile(business_name="Boutique Test", objectives=("increase_sales",))


def temporary_db(test, profile_data, rows):
    folder = Path(tempfile.mkdtemp())

    def cleanup():
        gc.collect()  # storage.py leaves connections to the garbage collector
        shutil.rmtree(folder, ignore_errors=True)

    test.addCleanup(cleanup)
    db = folder / "lab.db"
    REAL_INIT(db)
    if profile_data is not None:
        REAL_SAVE_PROFILE(profile_data, db)
    if rows:
        REAL_SAVE_INVENTORY(list(rows), db)
    return db


def simulated(frame=None):
    return predictions_to_candidates(
        mock_predict_week(WEEK) if frame is None else frame,
        category=CATEGORY, positive_only=True)


def prices(frame=None):
    return {p.product_id: p.price for p in simulated(frame)}


class Recorder:
    """Minimal stand-in for the streamlit module: records every text shown."""

    def __init__(self):
        self.calls = []

    @contextmanager
    def _block(self):
        yield self

    def tabs(self, labels):
        self.calls.append(("tabs", " | ".join(labels)))
        return [self._block() for _ in labels]

    def container(self, **kwargs):
        return self._block()

    def expander(self, label, **kwargs):
        self.calls.append(("expander", label))
        return self._block()

    def __getattr__(self, name):
        def record(text, *args, **kwargs):
            self.calls.append((name, str(text)))
        return record

    def text(self):
        return "\n".join(value for _, value in self.calls)


class PrepareTests(unittest.TestCase):

    def prepare(self, db, candidates=None, profile=PROFILE, **kwargs):
        return lab.prepare_strategy_lab(
            db, simulated() if candidates is None else candidates, profile=profile,
            simulation_week=WEEK, historical_prices=prices(), **kwargs)

    def test_missing_database_gives_a_message_and_creates_nothing(self):
        db = Path(tempfile.mkdtemp()) / "absent.db"
        self.addCleanup(shutil.rmtree, db.parent, True)
        result = self.prepare(db)
        self.assertIsNone(result.run)
        self.assertIn("Aucune donnée enregistrée", result.message)
        self.assertFalse(db.exists())

    def test_missing_profile_asks_to_save_it(self):
        result = self.prepare(temporary_db(self, None, [saved("A", 3)]))
        self.assertIsNone(result.run)
        self.assertIn("Enregistrez le profil", result.message)

    def test_invalid_profile_is_reported_without_technical_detail(self):
        data = profile_to_dict(PROFILE) | {"objectives": ["not_an_objective"]}
        result = self.prepare(temporary_db(self, data, [saved("A", 3)]))
        self.assertIsNone(result.run)
        self.assertEqual(result.level, "warning")
        self.assertNotIn("not_an_objective", result.message)

    def test_results_are_exactly_the_pipeline_results(self):
        db = temporary_db(self, profile_to_dict(PROFILE), [saved("A", 3), saved("B", 30)])
        result = self.prepare(db)
        request, _ = request_from_snapshot(
            REAL_READ(db), simulated(), simulation_week=WEEK, historical_prices=prices())
        direct = run_strategy(request)
        self.assertEqual(result.run.report().report_id, direct.report().report_id)
        self.assertEqual(result.run.diagnosis, direct.diagnosis)
        self.assertEqual(result.run.plan, direct.plan)
        self.assertEqual(result.notices, ())

    def test_displayed_profile_is_used_and_flagged_when_unsaved_changes_exist(self):
        db = temporary_db(self, profile_to_dict(PROFILE), [saved("A", 3)])
        shown = BusinessProfile(business_name="Boutique Test", objectives=("clear_stock",))
        result = self.prepare(db, profile=shown)
        self.assertEqual(result.run.request.profile, shown)
        self.assertTrue(any("pas encore enregistrées" in n for n in result.notices))

    def test_catalogue_difference_with_the_page_is_flagged(self):
        db = temporary_db(self, profile_to_dict(PROFILE), [saved("A", 3)])
        result = self.prepare(db, displayed_candidates=simulated())  # stock not merged
        self.assertTrue(any("catalogue enregistré diffère" in n for n in result.notices))

    def test_empty_product_list_gives_an_insufficient_diagnosis(self):
        result = self.prepare(temporary_db(self, profile_to_dict(PROFILE), []), candidates=[])
        self.assertEqual(result.run.diagnosis.readiness.level, "insufficient")
        self.assertEqual(result.run.plan.kpis, ())
        recorder = Recorder()
        lab.render_strategy_lab(recorder, result)
        self.assertIn("Aucun produit à analyser", recorder.text())
        self.assertIn("Aucun indicateur à suivre", recorder.text())

    def test_full_stockout_is_shown_as_not_eligible(self):
        db = temporary_db(self, profile_to_dict(PROFILE), [saved("A", 0), saved("B", 0)])
        result = self.prepare(db)
        self.assertIsNone(result.run.result.recommended_product)
        recorder = Recorder()
        lab.render_strategy_lab(recorder, result)
        self.assertIn("Non éligible", recorder.text())
        self.assertNotIn("Produit retenu", recorder.text())

    def test_invalid_saved_rows_are_reported(self):
        db = temporary_db(self, profile_to_dict(PROFILE), [saved("A", 3)])
        snapshot = REAL_READ(db)
        bad = snapshot.model_copy(update={"products": tuple(
            p.model_copy(update={"stock": p.stock.model_copy(
                update={"status": "invalid", "value": None, "raw": -4})})
            for p in snapshot.products)})
        with patch("business_data.read_business_snapshot", return_value=bad):
            result = self.prepare(db)
        self.assertTrue(result.ignored_rows)

    def test_unexpected_errors_are_logged_not_shown(self):
        with patch("business_data.read_business_snapshot",
                   side_effect=RuntimeError("SECRET-TRACE")), \
                self.assertLogs("shoppilot.strategy_lab", logging.ERROR):
            result = self.prepare("x.db")
        self.assertEqual(result.level, "error")
        self.assertNotIn("SECRET", result.message)

    def test_refused_input_is_logged_and_explained(self):
        db = temporary_db(self, profile_to_dict(PROFILE), [saved("A", 3)])
        with patch("strategy_lab_ui.run_strategy",
                   side_effect=StrategyInputError("simulation_week", "bad")), \
                self.assertLogs("shoppilot.strategy_lab", logging.WARNING):
            result = self.prepare(db)
        self.assertIsNone(result.run)
        self.assertIn("Vérifiez le profil", result.message)


class RenderTests(unittest.TestCase):

    def setUp(self):
        db = temporary_db(self, profile_to_dict(PROFILE), [saved("A", 3), saved("B", 30)])
        self.result = lab.prepare_strategy_lab(
            db, simulated(), profile=PROFILE, simulation_week=WEEK,
            historical_prices=prices())
        self.recorder = Recorder()
        lab.render_strategy_lab(self.recorder, self.result)
        self.text = self.recorder.text()

    def test_all_six_sections_are_present(self):
        self.assertIn("Diagnostic | Produits | Opportunités et risques | Canaux | "
                      "Plan de mesure | Données à compléter", self.text)

    def test_every_pipeline_statement_is_displayed(self):
        run = self.result.run
        d = run.diagnosis
        for observation in d.situation + d.opportunities + d.risks:
            self.assertIn(observation.statement, self.text)
        for assessment in d.products:
            self.assertIn(assessment.explanation, self.text)
            self.assertIn(f"{assessment.strategic_score:.1f}/100", self.text)
        for kpi in run.plan.kpis:
            self.assertIn(kpi.name, self.text)
            self.assertIn(kpi.how_to_measure, self.text)
            self.assertIn(kpi.target_rule, self.text)
        for review in run.plan.review_conditions:
            self.assertIn(review.trigger, self.text)
        for role in run.plan.channel_roles:
            self.assertIn(role.name, self.text)
        for item in run.context.missing:
            self.assertIn(item.statement, self.text)
        self.assertIn(lab.READINESS[d.readiness.level][0], self.text)

    def test_no_internal_names_raw_json_or_invented_targets(self):
        for internal in ("StrategyRun", "Observation", "ProductAssessment", "KPI(",
                         "evidence_ids", "not_set", "to_establish", "{\"", "None"):
            self.assertNotIn(internal, self.text)
        self.assertNotIn("Objectif chiffré :", self.text)
        for kind, _ in self.recorder.calls:
            self.assertNotIn(kind, ("json", "dataframe", "code"))

    def test_simulated_data_is_labelled(self):
        self.assertIn("simulation historique Olist", self.text)
        self.assertIn("ventes réelles", self.text)

    def test_unsuitable_channels_show_their_limitation_not_a_favourable_point(self):
        run = self.result.run
        by_id = {r.channel_id: r for r in run.channels.recommendations}
        for role in run.plan.channel_roles:
            line = lab.channel_line(role, by_id[role.channel_id])
            self.assertIn(line, self.text)
            if role.role == "not_suitable":
                self.assertNotIn("Recommandé pour plus tard", line)
                for reason in by_id[role.channel_id].reasons:
                    self.assertNotIn(reason, line)

    def test_products_without_commercial_name_get_a_readable_label(self):
        run = self.result.run
        nameless = run.diagnosis.products[0].model_copy(update={"commercial_name": None})
        fake = types.SimpleNamespace(diagnosis=types.SimpleNamespace(products=(nameless,)))
        self.assertTrue(lab.product_label(fake, nameless.product_id)
                        .startswith("Produit sans nom commercial"))


class StrategyLabPageTests(unittest.TestCase):
    """The Streamlit page, with the regression suite's mocks and a temporary database."""

    setUp_base = regressions.AppRegressionTests.setUp
    click = regressions.AppRegressionTests.click
    analyse = regressions.AppRegressionTests.analyse

    def setUp(self):
        self.setUp_base()
        self.snapshot_paths = []

        def save(rows, db_path):  # Saved rows become visible to the next snapshot.
            self.saves.append(rows)
            for row in rows:
                self.store[row["product_id"]] = row

        def reader(db_path, **kwargs):
            self.snapshot_paths.append(Path(db_path))
            db = temporary_db(self, self.stored_profile, self.store.values())
            return REAL_READ(db, **kwargs)

        for patcher in (patch("business_data.read_business_snapshot", reader),
                        patch("strategy.storage.save_inventory", save)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def save_default_profile(self):
        at = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"),
                               default_timeout=60).run()
        self.click(at, "Enregistrer le profil")
        self.stored_profile = dict(self.profile_saves[-1])

    def page_text(self, at):
        return "\n".join([m.value for m in at.markdown] + [c.value for c in at.caption]
                         + [i.value for i in at.info] + [w.value for w in at.warning])

    def expected_run(self):
        db = temporary_db(self, self.stored_profile, self.store.values())
        request, _ = request_from_snapshot(
            REAL_READ(db), simulated(), simulation_week=WEEK, historical_prices=prices())
        return run_strategy(request)

    def test_page_shows_the_pipeline_results(self):
        self.save_default_profile()
        self.store = {"A": saved("A", 12), "B": saved("B", 30)}
        at = self.analyse()
        text = self.page_text(at)
        run = self.expected_run()
        self.assertIn("Strategy Lab : diagnostic et plan d'action",
                      [s.value for s in at.subheader])
        self.assertIn(lab.READINESS[run.diagnosis.readiness.level][0], text)
        for assessment in run.diagnosis.products:
            self.assertIn(assessment.explanation, text)
        for kpi in run.plan.kpis:
            self.assertIn(kpi.how_to_measure, text)
        self.assertNotIn("pas encore enregistrées", text)
        self.assertNotIn("catalogue enregistré diffère", text)
        self.assertTrue(self.snapshot_paths)  # Saved data is read through the snapshot

    def test_page_asks_for_the_profile_when_none_is_saved(self):
        self.store = {"A": saved("A", 12)}
        at = self.analyse()
        self.assertTrue(any("Enregistrez le profil" in i.value for i in at.info))
        self.assertFalse(at.exception)

    def test_saving_stock_updates_the_diagnosis(self):
        self.save_default_profile()
        self.store = {"A": saved("A", 12), "B": saved("B", 30)}
        at = self.click(self.analyse(), "Enregistrer le stock et actualiser le classement")
        self.assertTrue(self.saves)
        text = self.page_text(at)
        self.assertNotIn("catalogue enregistré diffère", text)
        self.assertIn(lab.READINESS[self.expected_run().diagnosis.readiness.level][0], text)

    def test_full_stockout_page_shows_lab_and_keeps_existing_message(self):
        self.save_default_profile()
        self.store = {"A": saved("A", 0), "B": saved("B", 0)}
        at = self.analyse()
        self.assertTrue(any("Aucun produit à promouvoir" in e.value for e in at.error))
        self.assertIn("Non éligible", self.page_text(at))

    def test_no_simulated_sale_still_explains_the_situation(self):
        self.save_default_profile()
        zero = mock_predict_week(WEEK).assign(predicted_units_sold_next_7_days=[0.0, 0.0])
        with patch.dict(sys.modules, {"test_inference": types.SimpleNamespace(
                predict_week=lambda date: zero)}):
            at = self.analyse()
        text = self.page_text(at)
        self.assertIn("Aucun produit à analyser", text)
        self.assertIn(lab.READINESS["insufficient"][0], text)

    def test_campaign_generation_is_unchanged(self):
        self.save_default_profile()
        self.store = {"A": saved("A", 12), "B": saved("B", 30)}
        at = self.click(self.analyse(), "Générer la campagne")
        self.assertEqual(len(self.campaign_calls), 1)
        self.assertNotIn("budget_mad", self.campaign_calls[0])
        self.assertTrue(any("Reel mock" in m.value for m in at.markdown)
                        or any("Reel mock" in str(t.value) for t in at.text_area))
        self.assertIn("Strategy Lab : diagnostic et plan d'action",
                      [s.value for s in at.subheader])


if __name__ == "__main__":
    unittest.main()
