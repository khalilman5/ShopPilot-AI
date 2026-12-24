"""GET /api/dashboard/summary: real data of the connected shop only, read-only.

Temporary databases and the fake Olist simulation of the other tests (price 100 and 200,
category fashion_bags_accessories): data/shoppilot.db is never touched.
"""

import gc
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx2
from fastapi.testclient import TestClient

from api.main import create_app
from api.settings import Settings
from tests.test_business_api import PROFILE_BODY, product
from tests.test_strategy_service import A, B, simulate

URL = "/api/dashboard/summary"
SECRET = "Correct-Horse-42"


class DashboardTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())

        def cleanup():
            gc.collect()
            shutil.rmtree(self.folder, ignore_errors=True)

        self.addCleanup(cleanup)

    def app(self, **values):
        settings = Settings(db_path=self.folder / "shop.db", auth_enabled=True, simulate=simulate, **values)
        return create_app(settings)

    def account(self, email, profile=PROFILE_BODY, rows=(), app=None):
        client = self.enterContext(TestClient(app or self.app()))
        self.assertEqual(client.post("/api/auth/register", json={
            "name": "Test", "email": email, "password": SECRET}).status_code, 201)
        if profile is not None:
            self.assertEqual(client.put("/api/business/profile", json=profile).status_code, 200)
        if rows:
            saved = client.put("/api/business/catalogue", json={"rows": list(rows)})
            self.assertEqual(saved.status_code, 200, saved.text)
        return client

    def summary(self, client):
        response = client.get(URL)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_requires_a_session(self):
        anonymous = self.enterContext(TestClient(self.app()))
        response = anonymous.get(URL)
        self.assertEqual((response.status_code, response.json()["error"]["code"]), (401, "unauthorized"))

    def test_new_account_shows_explicit_empty_states(self):
        body = self.summary(self.account("vide@example.ma", profile=None))
        self.assertEqual(body["profile"]["state"], "not_saved")
        self.assertIsNone(body["profile"]["business_name"])
        self.assertEqual(body["catalogue"], {"saved_products": 0, "products": [], "total_stock": None,
                                             "out_of_stock": [], "incomplete_products": 0,
                                             "with_instagram_statistics": 0})
        self.assertEqual(body["copilot"], {"conversations": 0, "messages": 0,
                                           "last_conversation_title": None, "last_activity_at": None})
        self.assertEqual(body["strategy"], {"campaign_generation": "not_configured", "analysis_stored": False})

    def test_profile_and_saved_catalogue_are_reported_exactly(self):
        client = self.account("amal@example.ma", rows=[
            product(A, "Sac rose", 0, 150.0),
            product(B, "Sac noir", 9, 250.0, views=100, likes=5, comments=1, shares=0)])
        body = self.summary(client)
        profile = body["profile"]
        self.assertEqual(profile["state"], "saved")
        self.assertEqual(profile["business_name"], PROFILE_BODY["business_name"])
        self.assertEqual(profile["city"], PROFILE_BODY.get("city"))
        catalogue = body["catalogue"]
        self.assertEqual(catalogue["saved_products"], 2)
        self.assertEqual(catalogue["total_stock"], 9)
        self.assertEqual(catalogue["out_of_stock"], ["Sac rose"])
        self.assertEqual(catalogue["with_instagram_statistics"], 1)
        self.assertEqual(catalogue["incomplete_products"], 1)
        noir, rose = catalogue["products"]
        self.assertEqual(noir, {"name": "Sac noir", "price": 250.0, "stock_quantity": 9, "instagram_views": 100,
                                "instagram_likes": 5, "instagram_comments": 1, "instagram_shares": 0,
                                "engagement_rate": 6.0, "missing": []})
        self.assertEqual(rose["missing"], ["statistiques Instagram"])
        self.assertIsNone(rose["engagement_rate"])
        # Same engagement rate as Ma boutique (one calculation, not a second one).
        shown = {p["name"]: p for p in client.get("/api/business/catalogue").json()["products"]}
        self.assertEqual(shown["Sac noir"]["engagement_rate"], noir["engagement_rate"])

    def test_no_olist_simulation_data_is_reported(self):
        client = self.account("olist@example.ma", rows=[product(A, "Sac rose", 3, 150.0)])
        text = json.dumps(self.summary(client))
        for olist in (A, B, "fashion_bags", "200.0", "100.0", "predicted", "units_sold"):
            self.assertNotIn(olist, text)
        # B is in the simulated week but was never saved by the merchant: not counted.
        self.assertEqual(self.summary(client)["catalogue"]["saved_products"], 1)

    def test_changes_are_reflected_immediately(self):
        client = self.account("maj@example.ma", rows=[product(A, "Sac rose", 3, 150.0)])
        self.assertEqual(self.summary(client)["catalogue"]["products"][0]["stock_quantity"], 3)
        client.put("/api/business/catalogue", json={"rows": [product(A, "Sac rose", 160, 96.0)]})
        client.put("/api/business/profile", json={**PROFILE_BODY, "business_name": "Nouveau nom"})
        body = self.summary(client)
        self.assertEqual((body["catalogue"]["products"][0]["stock_quantity"],
                          body["catalogue"]["products"][0]["price"]), (160, 96.0))
        self.assertEqual(body["profile"]["business_name"], "Nouveau nom")

    def test_accounts_are_isolated(self):
        app = self.app()
        first = self.account("a@example.ma", rows=[product(A, "Sac rose", 3, 150.0)], app=app)
        second = self.account("b@example.ma", profile={**PROFILE_BODY, "business_name": "Autre boutique"},
                              rows=[product(A, "Babouches", 7, 90.0)], app=app)
        one, two = self.summary(first), self.summary(second)
        self.assertEqual([p["name"] for p in one["catalogue"]["products"]], ["Sac rose"])
        self.assertEqual([p["name"] for p in two["catalogue"]["products"]], ["Babouches"])
        self.assertEqual(two["profile"]["business_name"], "Autre boutique")
        self.assertNotEqual(one["profile"]["business_name"], "Autre boutique")

    def test_copilot_activity_is_counted_for_this_shop_only(self):
        app = self.app()
        client = self.account("chat@example.ma", app=app)
        other = self.account("silence@example.ma", app=app)
        chat = client.post("/api/copilot/conversations", json={}).json()["id"]
        reply = {"done": True, "message": {"role": "assistant", "content": json.dumps({"answer": "Réponse"})}}
        with patch("copilot.services.ollama.httpx2.post", return_value=httpx2.Response(200, json=reply)), \
                patch.dict(os.environ, {"OLLAMA_MODEL": "qwen3:4b"}):
            sent = client.post(f"/api/copilot/conversations/{chat}/messages", json={"content": "Bonjour"})
        self.assertEqual(sent.status_code, 201, sent.text)
        copilot = self.summary(client)["copilot"]
        self.assertEqual((copilot["conversations"], copilot["messages"], copilot["last_conversation_title"]),
                         (1, 2, "Bonjour"))
        self.assertEqual(self.summary(other)["copilot"]["conversations"], 0)

    def test_campaign_generation_status_never_exposes_the_key(self):
        client = self.account("gemini@example.ma", app=self.app(llm_configured=True))
        body = self.summary(client)
        self.assertEqual(body["strategy"]["campaign_generation"], "configured")
        self.assertNotIn("key", json.dumps(body).casefold())

    def test_reading_never_writes(self):
        client = self.account("lecture@example.ma", rows=[product(A, "Sac rose", 3, 150.0)])
        user_db = next((self.folder / "users").glob("*.db"))
        before = user_db.read_bytes()
        self.summary(client)
        self.summary(client)
        self.assertEqual(user_db.read_bytes(), before)

    def test_historical_mode_without_accounts(self):
        settings = Settings(db_path=self.folder / "solo.db", simulate=simulate)
        client = self.enterContext(TestClient(create_app(settings)))
        self.assertEqual(client.get(URL).json()["profile"]["state"], "not_saved")
        self.assertFalse((self.folder / "solo.db").exists())  # A read never creates the database


if __name__ == "__main__":
    unittest.main()
