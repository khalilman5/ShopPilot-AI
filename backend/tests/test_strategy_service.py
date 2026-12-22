"""Service layer for the future API: analyze_business / generate_campaign.

Temporary databases are written with the application's storage functions; the Olist
simulation and every LLM are replaced by fakes. data/shoppilot.db is never used.
"""

import gc
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import textwrap
import types
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import pandas as pd

import test_gemini
from strategy import storage
from strategy.models import BusinessProfile
from strategy.profile import profile_to_dict
from strategy.schemas import AnalyzeResponse, CampaignResponse
from strategy.service import analyze_business, generate_campaign
from tests.test_strategy_campaign import FakeGemini, answer
from tests.test_strategy_insights import FakeLLM, good_draft

ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 12, 22, 22, 0, tzinfo=timezone.utc)
A, B = "a" * 32, "b" * 32
PROFILE = BusinessProfile(business_name="Boutique Test", objectives=("increase_sales",),
                          budget_mad=2750.0, available_minutes=300, city="Rabat",
                          has_physical_store=False, has_customer_contacts=False)


def simulate(week, units=(8.0, 2.0)):
    return pd.DataFrame({
        "predicted_units_sold_next_7_days": list(units),
        "units_sold_last_7_days": [5, 5], "units_sold_last_30_days": [20, 20],
        "price": [100.0, 200.0], "product_category_name": ["fashion_bags_accessories"] * 2,
    }, index=[A, B])


def row(pid, name, stock):
    return {"product_id": pid, "name": name, "stock_quantity": stock, "price": 180.0,
            "category": "fashion_bags_accessories", "instagram_views": None,
            "instagram_likes": None, "instagram_comments": None, "instagram_shares": None}


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class ServiceTests(unittest.TestCase):

    def db(self, profile=PROFILE, rows=(row(A, "Sac rose", 6), row(B, "Sac noir", 4)),
           raw_profile=None):
        folder = Path(tempfile.mkdtemp())

        def cleanup():
            gc.collect()  # storage.py leaves connections to the garbage collector
            shutil.rmtree(folder, ignore_errors=True)

        self.addCleanup(cleanup)
        path = folder / "shop.db"
        storage.init_db(path)
        if raw_profile is not None or profile is not None:
            storage.save_profile(raw_profile or profile_to_dict(profile), path)
        if rows:
            storage.save_inventory(list(rows), path)
        gc.collect()
        return path

    # ---------- analyze ----------

    def test_analysis_returns_the_deterministic_report_as_json(self):
        path = self.db()
        before = sha(path)
        response = analyze_business({}, db_path=path, simulate=simulate, generated_at=NOW)
        self.assertEqual(response.status, "ok")
        self.assertIsNone(response.insights)
        self.assertTrue(response.data.simulated_demand)
        self.assertEqual(response.data.actual_sales, "not_recorded")
        self.assertEqual(response.report.selected_product_id, A)
        data = json.loads(response.model_dump_json())
        self.assertEqual(data["report"]["report_id"], response.report.report_id)
        self.assertEqual(AnalyzeResponse.model_validate_json(response.model_dump_json()), response)
        self.assertEqual(sha(path), before)  # read-only

    def test_analysis_is_reproducible(self):
        path = self.db()
        first = analyze_business(db_path=path, simulate=simulate, generated_at=NOW)
        second = analyze_business(db_path=path, simulate=simulate)
        self.assertEqual(first.report.report_id, second.report.report_id)

    def test_insights_are_optional_validated_and_never_required(self):
        path = self.db()
        base = analyze_business(db_path=path, simulate=simulate, generated_at=NOW)
        disabled = analyze_business({"include_insights": True}, db_path=path, simulate=simulate)
        self.assertEqual(disabled.insights.status, "disabled")
        with self.assertLogs("shoppilot.strategy.insights", "WARNING"):
            timeout = analyze_business({"include_insights": True}, db_path=path,
                                       simulate=simulate,
                                       insights_provider=FakeLLM(error=TimeoutError()))
        self.assertEqual((timeout.status, timeout.insights.status), ("ok", "timeout"))
        self.assertEqual(timeout.report.report_id, base.report.report_id)

        from strategy.insights import build_insights_input
        from strategy.service import build_run
        from strategy.schemas import AnalyzeRequest
        run, _, _ = build_run(AnalyzeRequest(), db_path=path, simulate=simulate)
        provider = FakeLLM(good_draft(build_insights_input(run)))
        ok = analyze_business({"include_insights": True}, db_path=path, simulate=simulate,
                              insights_provider=provider)
        self.assertEqual(ok.insights.status, "generated", ok.insights.issues)
        self.assertEqual(ok.insights.insights.report_id, ok.report.report_id)
        self.assertEqual(len(provider.calls), 1)
        json.loads(ok.model_dump_json())

    def test_request_errors(self):
        path = self.db()
        for request, field in (({"simulation_week": "2019-01-01"}, "simulation_week"),
                               ({"language": "en"}, "language"),
                               ({"db_path": "x"}, "db_path")):
            with self.subTest(request=request):
                response = analyze_business(request, db_path=path, simulate=simulate)
                self.assertEqual(response.error.code, "invalid_request")
                self.assertEqual(response.error.field, field)

    def test_data_errors(self):
        missing = Path(tempfile.mkdtemp()) / "absent.db"
        self.addCleanup(shutil.rmtree, missing.parent, True)
        self.assertEqual(analyze_business(db_path=missing, simulate=simulate).error.code,
                         "data_not_found")
        self.assertFalse(missing.exists())
        no_profile = self.db(profile=None)
        self.assertEqual(analyze_business(db_path=no_profile, simulate=simulate).error.code,
                         "profile_missing")
        bad = self.db(raw_profile=profile_to_dict(PROFILE) | {"objectives": ["nope"]})
        self.assertEqual(analyze_business(db_path=bad, simulate=simulate).error.code,
                         "profile_invalid")

    def test_simulation_and_unexpected_errors_are_not_exposed(self):
        path = self.db()

        def broken(week):
            raise RuntimeError("SECRET model path")

        with self.assertLogs("shoppilot.strategy.service", "ERROR"):
            response = analyze_business(db_path=path, simulate=broken)
        self.assertEqual(response.error.code, "simulation_unavailable")
        self.assertNotIn("SECRET", response.model_dump_json())
        with patch("business_data.read_business_snapshot", side_effect=RuntimeError("SECRET")), \
                self.assertLogs("shoppilot.strategy.service", "ERROR"):
            response = analyze_business(db_path=path, simulate=simulate)
        self.assertEqual(response.error.code, "internal_error")
        self.assertNotIn("SECRET", response.model_dump_json())

    def test_empty_catalogue_and_unknown_stock(self):
        path = self.db(rows=())
        empty = analyze_business(db_path=path, simulate=lambda w: simulate(w, units=(0.0, 0.0)))
        self.assertEqual(empty.status, "ok")
        self.assertIsNone(empty.report.presented_product_id)
        self.assertEqual(empty.report.diagnosis.readiness.level, "insufficient")
        unknown = analyze_business(db_path=path, simulate=simulate)
        self.assertNotIn(f"product.{A}.stock", {e.id for e in unknown.report.context.evidence})
        self.assertIn(f"missing.product.{A}.stock", {m.id for m in unknown.report.context.missing})
        # Unknown is not zero: the product stays eligible.
        self.assertTrue(unknown.report.diagnosis.products[0].eligible_for_promotion)

    # ---------- campaign ----------

    def campaign(self, path, request=None, **kwargs):
        fake = kwargs.pop("fake", FakeGemini(answer()))
        with patch.object(test_gemini, "appeler_gemini", fake):
            response = generate_campaign(request or {}, db_path=path,
                                         simulate=kwargs.pop("simulate", simulate),
                                         gemini_client=kwargs.pop("client", "client"),
                                         generated_at=NOW, **kwargs)
        return response, fake

    def test_campaign_from_the_saved_data(self):
        path = self.db()
        before = sha(path)
        response, fake = self.campaign(path)
        self.assertEqual(response.status, "ok")
        self.assertEqual(response.campaign.status, "generated", response.campaign.issues)
        self.assertEqual(response.campaign.product_id, A)
        self.assertEqual(response.campaign.mode, "promotion")
        self.assertEqual(len(fake.calls), 1)
        self.assertNotIn("2750", fake.calls[0]["prompt"])
        self.assertEqual(CampaignResponse.model_validate_json(response.model_dump_json()), response)
        self.assertEqual(sha(path), before)

    def test_campaign_refuses_an_outdated_report(self):
        path = self.db()
        report_id = analyze_business(db_path=path, simulate=simulate).report.report_id
        ok, _ = self.campaign(path, {"expected_report_id": report_id})
        self.assertEqual(ok.status, "ok")
        stale, fake = self.campaign(path, {"expected_report_id": "0" * 64})
        self.assertEqual(stale.error.code, "report_outdated")
        self.assertEqual(fake.calls, [])

    def test_campaign_report_id_format_is_checked_before_any_work(self):
        response, fake = self.campaign(self.db(), {"expected_report_id": "string"})
        self.assertEqual(response.error.code, "invalid_request")
        self.assertEqual(response.error.field, "expected_report_id")
        self.assertEqual(fake.calls, [])

    def test_campaign_without_configured_llm(self):
        response, fake = self.campaign(self.db(), client=None)
        self.assertEqual(response.campaign.status, "unavailable")
        self.assertEqual(response.campaign.error_type, "not_configured")
        self.assertEqual(fake.calls, [])

    def test_campaign_for_ineligible_and_empty_catalogues(self):
        stockout = self.db(rows=(row(A, "Sac rose", 0), row(B, "Sac noir", 0)))
        follow_up, _ = self.campaign(stockout, fake=FakeGemini(answer(
            legende_reel="Ce sac est en rupture : merci pour vos messages.",
            texte_story="Nous vous répondons en DM.")))
        self.assertEqual(follow_up.campaign.mode, "follow_up")
        self.assertIsNone(follow_up.campaign.call_to_action)
        empty, fake = self.campaign(self.db(rows=()), simulate=lambda w: simulate(w, (0.0, 0.0)))
        self.assertEqual(empty.campaign.status, "invalid_input")
        self.assertEqual(fake.calls, [])

    def test_campaign_validation_failure_is_structured(self):
        response, _ = self.campaign(self.db(), fake=FakeGemini(answer(
            texte_story="Paiement à la livraison disponible.")))
        self.assertEqual(response.status, "ok")
        self.assertEqual(response.campaign.status, "rejected")
        self.assertTrue(response.campaign.issues)
        self.assertEqual(response.campaign.error_type, "CampagneIncoherente")

    def test_campaign_with_insights_uses_two_calls(self):
        path = self.db()
        from strategy.insights import build_insights_input
        from strategy.service import build_run
        from strategy.schemas import AnalyzeRequest
        run, _, _ = build_run(AnalyzeRequest(), db_path=path, simulate=simulate)
        provider = FakeLLM(good_draft(build_insights_input(run)))
        response, fake = self.campaign(path, {"use_insights": True}, insights_provider=provider)
        self.assertEqual(response.insights.status, "generated")
        self.assertTrue(response.campaign.insights_used)
        self.assertEqual((len(provider.calls), len(fake.calls)), (1, 1))

    def test_json_round_trip_of_every_outcome(self):
        path = self.db()
        report_id = analyze_business(db_path=path, simulate=simulate).report.report_id
        no_products = lambda w: simulate(w, (0.0, 0.0))  # noqa: E731
        with self.assertLogs(level="WARNING"):
            cases = {
                "analysis": analyze_business(db_path=path, simulate=simulate),
                "no products": analyze_business(db_path=self.db(rows=()), simulate=no_products),
                "llm unavailable": analyze_business(
                    {"include_insights": True}, db_path=path, simulate=simulate,
                    insights_provider=FakeLLM(error=RuntimeError("down"))),
                "missing profile": analyze_business(db_path=self.db(profile=None),
                                                    simulate=simulate),
                "invalid input": analyze_business({"language": "en"}, db_path=path,
                                                  simulate=simulate),
                "campaign": self.campaign(path, {"expected_report_id": report_id})[0],
                "campaign rejected": self.campaign(path, fake=FakeGemini(answer(
                    texte_story="Paiement à la livraison disponible.")))[0],
                "stale report": self.campaign(path, {"expected_report_id": "0" * 64})[0],
            }
        for name, response in cases.items():
            with self.subTest(case=name):
                model = type(response)
                text = response.model_dump_json()
                self.assertEqual(model.model_validate_json(text), response)
                # As a client would: parsed JSON sent back as JSON (strict contracts
                # validate JSON input; see CampaignBrief.from_dict).
                self.assertEqual(model.model_validate_json(json.dumps(json.loads(text))), response)
        self.assertEqual(cases["llm unavailable"].insights.status, "unavailable")
        self.assertEqual(cases["campaign rejected"].campaign.status, "rejected")
        self.assertEqual(cases["stale report"].error.code, "report_outdated")

    # ---------- independence ----------

    def test_backend_runs_without_streamlit(self):
        path = self.db()
        script = textwrap.dedent(f"""
            import sys, json
            import pandas as pd
            from strategy.service import analyze_business
            frame = pd.DataFrame({{
                "predicted_units_sold_next_7_days": [8.0, 2.0],
                "units_sold_last_7_days": [5, 5], "units_sold_last_30_days": [20, 20],
                "price": [100.0, 200.0],
                "product_category_name": ["fashion_bags_accessories"] * 2}},
                index=["{A}", "{B}"])
            r = analyze_business(db_path=r"{path}", simulate=lambda w: frame)
            loaded = {{m.split('.')[0] for m in sys.modules}}
            print(json.dumps([r.status, sorted(loaded & {{'streamlit', 'test_gemini', 'google'}})]))
        """)
        out = subprocess.run([sys.executable, "-c", script], cwd=ROOT, capture_output=True,
                             text=True, check=True)
        self.assertEqual(json.loads(out.stdout.strip().splitlines()[-1]), ["ok", []])


if __name__ == "__main__":
    unittest.main()
