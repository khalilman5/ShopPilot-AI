"""J8.5: minimal FastAPI layer (api/). Skipped when FastAPI is not installed.

Temporary databases, fake Olist simulation and a fake Gemini SDK client: no key,
no network, data/shoppilot.db never used.
"""

import gc
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from strategy import storage
from strategy.profile import profile_to_dict
from strategy.schemas import AnalyzeResponse, CampaignResponse
from tests.test_llm_adapter import FakeSDK, ReadTimeout
from tests.test_strategy_campaign import answer
from tests.test_strategy_insights import good_draft
from tests.test_strategy_service import PROFILE, A, B, row, simulate

try:
    from fastapi.testclient import TestClient
    from api.main import create_app
    from api.settings import Settings, settings_from_env
    HAVE_FASTAPI = True
except ImportError:  # pragma: no cover - depends on the environment
    HAVE_FASTAPI = False

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(HAVE_FASTAPI, "FastAPI non installé (requirements-api.txt)")
class ApiTests(unittest.TestCase):

    def make_db(self, profile=PROFILE, rows=(row(A, "Sac rose", 6), row(B, "Sac noir", 4))):
        folder = Path(tempfile.mkdtemp())

        def cleanup():
            gc.collect()
            shutil.rmtree(folder, ignore_errors=True)

        self.addCleanup(cleanup)
        path = folder / "shop.db"
        storage.init_db(path)
        if profile is not None:
            storage.save_profile(profile_to_dict(profile), path)
        if rows:
            storage.save_inventory(list(rows), path)
        gc.collect()
        return path

    def client(self, db=None, sdk=None, simulation=simulate, **values):
        settings = Settings(db_path=db or self.make_db(), simulate=simulation,
                            gemini_client_factory=lambda: sdk,
                            llm_configured=sdk is not None, **values)
        return TestClient(create_app(settings), raise_server_exceptions=False)

    # ---------- health ----------

    def test_health_reports_state_without_secrets_or_paths(self):
        db = self.make_db()
        body = self.client(db).get("/health").json()
        self.assertEqual(body["status"], "ok")
        self.assertEqual(body["database"], "available")
        self.assertEqual(body["llm"], "not_configured")
        self.assertEqual(body["authentication"], "disabled")  # Historical mode (SHOPPILOT_AUTH unset)
        self.assertNotIn(str(db), json.dumps(body))

    # ---------- analyze ----------

    def test_analyze_returns_the_service_response(self):
        response = self.client().post("/api/strategy/analyze", json={})
        self.assertEqual(response.status_code, 200)
        parsed = AnalyzeResponse.model_validate_json(response.text)
        self.assertEqual(parsed.report.selected_product_id, A)
        self.assertIsNone(parsed.insights)

    def test_analyze_exposes_score_confidence_and_missing_reasons(self):
        products = self.client().post("/api/strategy/analyze", json={}).json()[
            "report"]["diagnosis"]["products"]
        for p in products:
            self.assertIn(p["confidence"], ("high", "medium", "low", "none"))
            self.assertIn(p["data_status"], ("complete", "partial", "none"))
            self.assertTrue(0 <= p["data_coverage"] <= 1)
            for c in p["contributions"]:
                self.assertEqual(c["missing_reason"] is None, c["status"] == "known")

    def test_the_profile_and_database_are_chosen_by_the_server(self):
        client = self.client()
        for body, field in (({"profile_id": "other"}, "profile_id"), ({"db_path": "x.db"}, "db_path"),
                            ({"simulation_week": "2020-01-01"}, "simulation_week")):
            with self.subTest(field=field):
                response = client.post("/api/strategy/analyze", json=body)
                self.assertEqual(response.status_code, 422)
                self.assertEqual(response.json()["error"],
                                 {"code": "invalid_request",
                                  "message": "Requête invalide : vérifiez les paramètres.",
                                  "field": field})
        seen = []
        import business_data
        real = business_data.read_business_snapshot

        def reader(path, **kwargs):
            seen.append(kwargs.get("profile_id"))
            return real(path, **kwargs)

        with patch("business_data.read_business_snapshot", reader):
            self.client(profile_id="default").post("/api/strategy/analyze", json={})
        self.assertEqual(seen, ["default"])

    def test_malformed_json(self):
        response = self.client().post("/api/strategy/analyze", content=b"{not json",
                                      headers={"Content-Type": "application/json"})
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()["error"]["code"], "invalid_request")

    def test_error_status_codes(self):
        missing = Path(tempfile.mkdtemp()) / "absent.db"
        self.addCleanup(shutil.rmtree, missing.parent, True)
        cases = [
            (self.client(missing), 404, "data_not_found"),
            (self.client(self.make_db(profile=None)), 409, "profile_missing"),
        ]

        def broken(week):
            raise RuntimeError("SECRET path C:/model")

        cases.append((self.client(simulation=broken), 503, "simulation_unavailable"))
        for client, status, code in cases:
            with self.subTest(code=code), self.assertLogs(level="WARNING") if code == \
                    "simulation_unavailable" else _nothing():
                response = client.post("/api/strategy/analyze", json={})
                self.assertEqual(response.status_code, status)
                self.assertEqual(response.json()["error"]["code"], code)
                self.assertNotIn("SECRET", response.text)

    def test_empty_catalogue(self):
        client = self.client(self.make_db(rows=()), simulation=lambda w: simulate(w, (0.0, 0.0)))
        body = client.post("/api/strategy/analyze", json={}).json()
        self.assertEqual(body["status"], "ok")
        self.assertIsNone(body["report"]["presented_product_id"])

    def test_insights_success_and_llm_unavailable(self):
        db = self.make_db()
        disabled = self.client(db).post("/api/strategy/analyze", json={"include_insights": True})
        self.assertEqual(disabled.json()["insights"]["status"], "disabled")
        with self.assertLogs("shoppilot.strategy.insights", "WARNING"):
            timeout = self.client(db, sdk=FakeSDK(ReadTimeout())).post(
                "/api/strategy/analyze", json={"include_insights": True})
        self.assertEqual((timeout.status_code, timeout.json()["insights"]["status"]), (200, "timeout"))
        self.assertIsNotNone(timeout.json()["report"])  # deterministic result kept

        from strategy.insights import build_insights_input
        from strategy.schemas import AnalyzeRequest
        from strategy.service import build_run
        run, _, _ = build_run(AnalyzeRequest(), db_path=db, simulate=simulate)
        sdk = FakeSDK(json.dumps(good_draft(build_insights_input(run)), ensure_ascii=False))
        ok = self.client(db, sdk=sdk).post("/api/strategy/analyze", json={"include_insights": True})
        self.assertEqual(ok.json()["insights"]["status"], "generated")
        self.assertEqual(ok.json()["insights"]["insights"]["report_id"], ok.json()["report"]["report_id"])

    def test_unexpected_errors_hide_details(self):
        with patch("api.routes.strategy.analyze_business", side_effect=RuntimeError("SECRET trace")), \
                self.assertLogs("shoppilot.api", "ERROR"):
            response = self.client().post("/api/strategy/analyze", json={})
        self.assertEqual(response.status_code, 500)
        self.assertEqual(response.json()["error"]["code"], "internal_error")
        self.assertNotIn("SECRET", response.text)
        self.assertNotIn("Traceback", response.text)

    # ---------- campaign ----------

    def test_campaign_success_validation_failure_and_stale_report(self):
        db = self.make_db()
        report_id = self.client(db).post("/api/strategy/analyze", json={}).json()["report"]["report_id"]
        ok = self.client(db, sdk=FakeSDK(answer())).post(
            "/api/strategy/campaign", json={"expected_report_id": report_id})
        self.assertEqual(ok.status_code, 200)
        parsed = CampaignResponse.model_validate_json(ok.text)
        self.assertEqual(parsed.campaign.status, "generated")
        self.assertEqual(parsed.campaign.validation, {"valid": True, "issues": []})

        refused = self.client(db, sdk=FakeSDK(answer(texte_story="Paiement à la livraison."))).post(
            "/api/strategy/campaign", json={})
        self.assertEqual(refused.status_code, 200)
        self.assertEqual(refused.json()["campaign"]["status"], "rejected")
        self.assertTrue(refused.json()["campaign"]["issues"])

        sdk = FakeSDK(answer())
        stale = self.client(db, sdk=sdk).post("/api/strategy/campaign",
                                               json={"expected_report_id": "0" * 64})
        self.assertEqual(stale.status_code, 409)
        self.assertEqual(stale.json()["error"]["code"], "report_outdated")
        self.assertEqual(sdk.requests, [])

    # ---------- analyze → report_id → campaign (409 diagnosis) ----------

    def test_full_flow_analyze_then_campaign_with_its_report_id(self):
        db = self.make_db()
        params = {"simulation_week": "2018-06-23", "language": "fr"}
        analysis = self.client(db).post("/api/strategy/analyze", json=params)
        self.assertEqual(analysis.status_code, 200)
        report_id = analysis.json()["report"]["report_id"]
        sdk = FakeSDK(answer())
        response = self.client(db, sdk=sdk).post(
            "/api/strategy/campaign", json={**params, "expected_report_id": report_id})
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["report_id"], report_id)
        self.assertEqual(body["campaign"]["status"], "generated")
        self.assertEqual(body["campaign"]["report_id"], report_id)
        self.assertEqual(len(sdk.requests), 1)

    def test_swagger_default_examples_do_not_conflict(self):
        db = self.make_db()
        spec = create_app(Settings(db_path=db)).openapi()
        for path, sdk in (("/api/strategy/analyze", None), ("/api/strategy/campaign", FakeSDK(answer()))):
            examples = spec["paths"][path]["post"]["requestBody"]["content"]["application/json"]["examples"]
            with self.subTest(path=path):
                response = self.client(db, sdk=sdk).post(path, json=examples["default"]["value"])
                self.assertEqual(response.status_code, 200, response.text)

    def test_placeholder_report_id_is_a_clear_422_not_a_409(self):
        for value in ("string", "<report.report_id de /api/strategy/analyze>", "A" * 64, "0" * 63):
            with self.subTest(value=value):
                sdk = FakeSDK(answer())
                response = self.client(sdk=sdk).post("/api/strategy/campaign",
                                                     json={"expected_report_id": value})
                self.assertEqual(response.status_code, 422)
                self.assertEqual(response.json()["error"]["field"], "expected_report_id")
                self.assertEqual(sdk.requests, [])

    def test_report_id_from_other_parameters_is_explained(self):
        db = self.make_db()
        report_id = self.client(db).post("/api/strategy/analyze", json={"language": "fr"}).json()[
            "report"]["report_id"]
        response = self.client(db, sdk=FakeSDK(answer())).post(
            "/api/strategy/campaign", json={"language": "ary", "expected_report_id": report_id})
        self.assertEqual(response.status_code, 409)
        body = response.json()
        self.assertEqual(body["error"]["code"], "report_outdated")
        self.assertIn("langue", body["error"]["message"])
        self.assertNotEqual(body["report_id"], report_id)  # current id returned to the client

    def test_report_id_becomes_stale_when_saved_data_change(self):
        db = self.make_db()
        old = self.client(db).post("/api/strategy/analyze", json={}).json()["report"]["report_id"]
        storage.save_inventory([row(A, "Sac rose", 2), row(B, "Sac noir", 4)], db)
        gc.collect()
        sdk = FakeSDK(answer())
        stale = self.client(db, sdk=sdk).post("/api/strategy/campaign",
                                              json={"expected_report_id": old})
        self.assertEqual(stale.status_code, 409)
        self.assertEqual(stale.json()["error"]["code"], "report_outdated")
        self.assertEqual(sdk.requests, [])
        fresh = self.client(db).post("/api/strategy/analyze", json={}).json()["report"]["report_id"]
        self.assertNotEqual(fresh, old)
        self.assertEqual(stale.json()["report_id"], fresh)
        ok = self.client(db, sdk=FakeSDK(answer())).post("/api/strategy/campaign",
                                                         json={"expected_report_id": fresh})
        self.assertEqual(ok.status_code, 200)

    def test_conflicts_are_documented_in_swagger(self):
        spec = create_app(Settings(db_path=Path("x.db"))).openapi()
        conflict = spec["paths"]["/api/strategy/campaign"]["post"]["responses"]["409"]
        self.assertIn("report_outdated", conflict["description"])
        week = spec["components"]["schemas"]["CampaignOptions"]["properties"]["expected_report_id"]
        self.assertIn("report.report_id", week["description"])

    def test_campaign_without_llm(self):
        body = self.client().post("/api/strategy/campaign", json={}).json()
        self.assertEqual(body["campaign"]["status"], "unavailable")
        self.assertEqual(body["campaign"]["error_type"], "not_configured")

    # ---------- CORS, settings, independence ----------

    def test_cors_is_explicit(self):
        client = self.client(cors_origins=("http://localhost:5173",))
        allowed = client.options("/api/strategy/analyze", headers={
            "Origin": "http://localhost:5173", "Access-Control-Request-Method": "POST"})
        self.assertEqual(allowed.headers.get("access-control-allow-origin"), "http://localhost:5173")
        other = client.options("/api/strategy/analyze", headers={
            "Origin": "https://evil.example", "Access-Control-Request-Method": "POST"})
        self.assertIsNone(other.headers.get("access-control-allow-origin"))

    def test_settings_from_environment(self):
        settings = settings_from_env({"SHOPPILOT_DEMO": "1", "GEMINI_API_KEY": "secret-value",
                                      "SHOPPILOT_CORS_ORIGINS": "http://localhost:3000"})
        self.assertEqual(settings.db_path.name, "shoppilot_demo.db")
        self.assertTrue(settings.llm_configured)
        self.assertEqual(settings.cors_origins, ("http://localhost:3000",))
        self.assertNotIn("secret", repr(settings))
        self.assertEqual(settings_from_env({}).db_path.name, "shoppilot.db")
        for bad in ("*", "http://a.example,*", "localhost:5173"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                settings_from_env({"SHOPPILOT_CORS_ORIGINS": bad})

    def test_published_openapi_contract_is_up_to_date(self):
        spec = create_app(Settings(db_path=Path("data/x.db"))).openapi()
        published = json.loads((ROOT / "docs" / "openapi.json").read_text(encoding="utf-8"))
        self.assertEqual(published, json.loads(json.dumps(spec)),
                         "regenerate docs/openapi.json (see docs/STRATEGY_API.md)")
        self.assertEqual(sorted(spec["paths"]),
                         ["/api/auth/login", "/api/auth/logout", "/api/auth/me", "/api/auth/register",
                          "/api/business/catalogue", "/api/business/channels",
                          "/api/business/options", "/api/business/profile",
                          "/api/copilot/conversations",
                          "/api/copilot/conversations/{conversation_id}/messages",
                          "/api/creative/ads/approve", "/api/creative/ads/generate",
                          "/api/creative/ads/invalidate", "/api/creative/ads/recheck",
                          "/api/creative/claimguard/analyze", "/api/creative/images/generate",
                          "/api/creative/images/{job_id}", "/api/creative/images/{job_id}/image",
                          "/api/dashboard/summary",
                          "/api/ml-xai/categories", "/api/ml-xai/forecast",
                          "/api/strategy/analyze", "/api/strategy/campaign", "/health"])
        week = spec["components"]["schemas"]["AnalyzeOptions"]["properties"]["simulation_week"]
        self.assertEqual(week["enum"], ["2018-06-16", "2018-06-23"])
        self.assertNotIn("profile_id", spec["components"]["schemas"]["AnalyzeOptions"]["properties"])

    def test_api_imports_without_streamlit_and_without_side_effects(self):
        code = ("import sys, os; import api.main; "
                "print(sorted({m.split('.')[0] for m in sys.modules} & {'streamlit','test_gemini'}),"
                " 'GEMINI_API_KEY' in os.environ)")
        out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True,
                             text=True, check=True, env=_env_without_key())
        self.assertEqual(out.stdout.strip(), "[] False")


class _nothing:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _env_without_key():
    import os
    return {k: v for k, v in os.environ.items() if k != "GEMINI_API_KEY"}


if __name__ == "__main__":
    unittest.main()
