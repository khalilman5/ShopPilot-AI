"""Phase B3: protected business and strategy routes, one database per user.

Temporary folders only: the real data/ databases are checked unchanged.
"""

import gc
import hashlib
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

from api.auth.storage import AuthStore
from strategy import storage
from strategy.business_schemas import ProfileInput
from strategy.profile import profile_to_dict
from tests.test_business_api import PROFILE_BODY, product
from tests.test_llm_adapter import FakeSDK
from tests.test_strategy_campaign import answer
from tests.test_strategy_service import PROFILE, A, B, row, simulate

try:
    from fastapi.testclient import TestClient

    from api.main import create_app
    from api.settings import ROOT, Settings, settings_from_env
    HAVE_FASTAPI = True
except ImportError:  # pragma: no cover - depends on the environment
    HAVE_FASTAPI = False

SECRET = "Correct-Horse-42"
COOKIE = "shoppilot_session"
PROTECTED = [("GET", "/api/business/profile", None), ("PUT", "/api/business/profile", PROFILE_BODY),
             ("GET", "/api/business/channels", None), ("GET", "/api/business/catalogue", None),
             ("PUT", "/api/business/catalogue", {"rows": [product(A)]}),
             ("POST", "/api/strategy/analyze", {}), ("POST", "/api/strategy/campaign", {})]
# The profile of the strategy test suite, sent through the API (the fake Gemini answer fits it).
STRATEGY_PROFILE = {k: v for k, v in profile_to_dict(PROFILE).items() if k in ProfileInput.model_fields}
REAL_DATABASES = ("shoppilot.db", "shoppilot_demo.db", "auth.db", "auth_demo.db")


def sha(path: Path):
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None


def tables(path: Path):
    with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)) as connection:
        return {r[0] for r in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}


@unittest.skipUnless(HAVE_FASTAPI, "FastAPI non installé (requirements-api.txt)")
class AuthIsolationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.real_before = {name: sha(ROOT / "data" / name) for name in REAL_DATABASES}

    @classmethod
    def tearDownClass(cls):
        after = {name: sha(ROOT / "data" / name) for name in REAL_DATABASES}
        assert after == cls.real_before, "a real database of data/ was modified"

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        # A historical shop database exists: authenticated users must never see or change it.
        self.legacy = self.tmp / "shop.db"
        storage.init_db(self.legacy)
        storage.save_profile(profile_to_dict(PROFILE), self.legacy)
        storage.save_inventory([row(A, "Sac historique", 3)], self.legacy)
        gc.collect()
        self.legacy_sha = sha(self.legacy)
        self.sdk = FakeSDK(answer())
        self.settings = Settings(db_path=self.legacy, simulate=simulate, auth_enabled=True,
                                 gemini_client_factory=lambda: self.sdk, llm_configured=True)
        self.app = create_app(self.settings)

        def cleanup():
            gc.collect()
            shutil.rmtree(self.tmp, ignore_errors=True)

        self.addCleanup(cleanup)

    def tearDown(self):
        gc.collect()
        self.assertEqual(sha(self.legacy), self.legacy_sha, "the historical database was modified")

    # ---------- helpers ----------

    def client(self, app=None):
        client = TestClient(app or self.app, raise_server_exceptions=False)
        self.addCleanup(client.close)
        return client

    def user(self, email="amal@example.ma", name="Amal"):
        client = self.client()
        response = client.post("/api/auth/register", json={"name": name, "email": email, "password": SECRET})
        self.assertEqual(response.status_code, 201, response.text)
        return client, response.json()["user"]["id"]

    def call(self, client, method, path, body=None, **kwargs):
        response = client.request(method, path, json=body, **kwargs)
        gc.collect()  # Windows: release SQLite files before the next check
        return response

    def db_of(self, user_id):
        return self.settings.users_dir / f"{user_id}.db"

    def assertUnauthorized(self, response):
        self.assertEqual(response.status_code, 401, response.text)
        self.assertEqual(response.json(), {"status": "error", "error": {
            "code": "unauthorized", "message": "Vous n'êtes pas connecté.", "field": None}})

    # ---------- 1, 9: anonymous access ----------

    def test_every_protected_route_needs_a_session(self):
        client = self.client()
        for method, path, body in PROTECTED:
            with self.subTest(route=f"{method} {path}"):
                self.assertUnauthorized(self.call(client, method, path, body))
        self.assertFalse(self.settings.users_dir.exists())
        self.assertEqual(self.sdk.requests, [])

    def test_options_stay_public_and_static(self):
        anonymous = self.client().get("/api/business/options")
        self.assertEqual(anonymous.status_code, 200)
        connected, _ = self.user()
        self.assertEqual(connected.get("/api/business/options").json(), anonymous.json())
        self.assertEqual(self.client().get("/health").json()["authentication"], "enabled")

    # ---------- 2, 3, 4: a connected user works on their own database ----------

    def test_user_database_is_created_on_first_access_with_the_existing_schema(self):
        client, user_id = self.user()
        self.assertFalse(self.db_of(user_id).exists())  # Registering alone creates nothing
        response = self.call(client, "GET", "/api/business/profile")
        self.assertEqual(response.json()["state"], "not_saved")
        self.assertEqual(tables(self.db_of(user_id)), {"product_inventory"})
        self.call(client, "PUT", "/api/business/profile", PROFILE_BODY)
        self.assertEqual(tables(self.db_of(user_id)), {"product_inventory", "business_profile"})
        self.assertEqual(list(self.settings.users_dir.iterdir()), [self.db_of(user_id)])

    def test_user_reads_and_updates_their_profile(self):
        client, user_id = self.user()
        response = self.call(client, "PUT", "/api/business/profile", PROFILE_BODY)
        self.assertEqual(response.status_code, 200, response.text)
        body = self.call(client, "GET", "/api/business/profile").json()
        self.assertEqual((body["state"], body["profile"]["business_name"]), ("saved", "Boutique Amal"))
        changed = {**PROFILE_BODY, "city": "Oujda"}
        self.call(client, "PUT", "/api/business/profile", changed)
        self.assertEqual(self.call(client, "GET", "/api/business/profile").json()["profile"]["city"], "Oujda")
        self.assertEqual(storage.load_profile(self.db_of(user_id))["city"], "Oujda")
        self.assertEqual(self.call(client, "GET", "/api/business/channels").status_code, 200)

    def test_user_reads_and_updates_their_catalogue(self):
        client, user_id = self.user()
        listed = self.call(client, "GET", "/api/business/catalogue").json()
        self.assertEqual({p["product_id"] for p in listed["products"]} >= {A, B}, True)
        response = self.call(client, "PUT", "/api/business/catalogue",
                             {"rows": [product(A, "Sac rose", 0), product(B, "Sac noir", 9)]})
        self.assertEqual(response.status_code, 200, response.text)
        products = {p["product_id"]: p for p in self.call(client, "GET", "/api/business/catalogue").json()["products"]}
        self.assertEqual((products[A]["stock_quantity"], products[B]["stock_quantity"]), (0, 9))
        self.assertEqual(storage.load_inventory([A, B], self.db_of(user_id))[B]["stock_quantity"], 9)

    def test_user_uses_strategy_lab(self):
        client, _ = self.user()
        self.assertEqual(self.call(client, "POST", "/api/strategy/analyze", {}).json()["error"]["code"],
                         "profile_missing")
        self.assertEqual(self.call(client, "PUT", "/api/business/profile", STRATEGY_PROFILE).status_code, 200)
        self.call(client, "PUT", "/api/business/catalogue", {"rows": [product(A, "Sac rose", 6), product(B, "Sac noir", 4)]})
        analysis = self.call(client, "POST", "/api/strategy/analyze", {})
        self.assertEqual(analysis.status_code, 200, analysis.text)
        report = analysis.json()["report"]
        self.assertEqual(report["promotion_status"], "eligible_product")
        campaign = self.call(client, "POST", "/api/strategy/campaign", {"expected_report_id": report["report_id"]})
        self.assertEqual(campaign.status_code, 200, campaign.text)
        self.assertEqual(campaign.json()["campaign"]["status"], "generated")

    # ---------- 5, 6: two users are independent ----------

    def test_second_user_does_not_see_the_first_profile(self):
        first, first_id = self.user()
        self.call(first, "PUT", "/api/business/profile", PROFILE_BODY)
        second, second_id = self.user(email="karim@example.ma", name="Karim")
        self.assertEqual(self.call(second, "GET", "/api/business/profile").json()["state"], "not_saved")
        self.assertEqual(self.call(second, "GET", "/api/business/channels").json()["error"]["code"], "profile_missing")
        self.assertEqual(self.call(second, "POST", "/api/strategy/analyze", {}).json()["error"]["code"], "profile_missing")
        self.call(second, "PUT", "/api/business/profile", {**PROFILE_BODY, "business_name": "Boutique Karim"})
        self.assertEqual(self.call(first, "GET", "/api/business/profile").json()["profile"]["business_name"], "Boutique Amal")
        self.assertNotEqual(self.db_of(first_id), self.db_of(second_id))
        # Neither sees the historical shop of the configured database either.
        for user_id, name in ((first_id, "Boutique Amal"), (second_id, "Boutique Karim")):
            self.assertEqual(storage.load_profile(self.db_of(user_id))["business_name"], name)
        self.assertEqual(storage.load_profile(self.legacy)["business_name"], PROFILE.business_name)

    def test_catalogues_are_independent(self):
        first, first_id = self.user()
        second, second_id = self.user(email="karim@example.ma", name="Karim")
        self.call(first, "PUT", "/api/business/catalogue", {"rows": [product(A, "Sac rose", 0)]})
        self.call(second, "PUT", "/api/business/catalogue", {"rows": [product(A, "Cabas Karim", 12)]})
        mine = {p["product_id"]: p for p in self.call(first, "GET", "/api/business/catalogue").json()["products"]}
        theirs = {p["product_id"]: p for p in self.call(second, "GET", "/api/business/catalogue").json()["products"]}
        self.assertEqual((mine[A]["name"], mine[A]["stock_quantity"]), ("Sac rose", 0))
        self.assertEqual((theirs[A]["name"], theirs[A]["stock_quantity"]), ("Cabas Karim", 12))
        self.assertEqual(storage.load_inventory([A], self.db_of(first_id))[A]["stock_quantity"], 0)
        self.assertEqual(storage.load_inventory([A], self.db_of(second_id))[A]["stock_quantity"], 12)
        self.assertNotIn("Sac historique", str(mine) + str(theirs))

    # ---------- 7: expired or revoked sessions ----------

    def test_expired_session_loses_access(self):
        _, user_id = self.user()
        token, _ = AuthStore(self.settings.auth_db_path).create_session(
            user_id, ttl=timedelta(hours=1), now=datetime.now(timezone.utc) - timedelta(hours=2))
        client = self.client()
        client.cookies.set(COOKIE, token)
        response = self.call(client, "GET", "/api/business/profile")
        self.assertUnauthorized(response)
        self.assertIn("Max-Age=0", response.headers["set-cookie"])

    def test_revoked_session_loses_access(self):
        client, _ = self.user()
        token = client.cookies.get(COOKIE)
        self.assertEqual(self.call(client, "GET", "/api/business/profile").status_code, 200)
        client.post("/api/auth/logout")
        self.assertUnauthorized(self.call(client, "GET", "/api/business/profile"))
        replay = self.client()
        replay.cookies.set(COOKIE, token)
        for method, path, body in PROTECTED:
            with self.subTest(route=f"{method} {path}"):
                self.assertUnauthorized(self.call(replay, method, path, body))

    # ---------- 8: the client cannot choose whose data ----------

    def test_client_cannot_select_another_users_database(self):
        victim, victim_id = self.user()
        self.call(victim, "PUT", "/api/business/profile", PROFILE_BODY)
        victim_sha = sha(self.db_of(victim_id))
        attacker, attacker_id = self.user(email="karim@example.ma", name="Karim")
        tricks = {"params": {"user_id": victim_id, "profile_id": victim_id, "db_path": str(self.db_of(victim_id))},
                  "headers": {"X-User-Id": victim_id, "X-Profile-Id": victim_id}}
        self.assertEqual(self.call(attacker, "GET", "/api/business/profile", **tricks).json()["state"], "not_saved")
        for path, body in (("/api/business/profile", {**PROFILE_BODY, "profile_id": victim_id}),
                           ("/api/business/profile", {**PROFILE_BODY, "user_id": victim_id})):
            with self.subTest(field=list(body)[-1]):
                response = self.call(attacker, "PUT", path, body)
                self.assertEqual((response.status_code, response.json()["error"]["code"]), (422, "invalid_request"))
        for field in ("profile_id", "user_id", "db_path"):
            with self.subTest(field=field):
                response = self.call(attacker, "POST", "/api/strategy/analyze", {field: victim_id})
                self.assertEqual(response.status_code, 422)
        # A forged cookie (the victim's id instead of a session token) opens nothing.
        forged = self.client()
        forged.cookies.set(COOKIE, victim_id)
        self.assertUnauthorized(self.call(forged, "GET", "/api/business/profile"))
        self.assertEqual(sha(self.db_of(victim_id)), victim_sha)
        self.assertEqual(storage.load_profile(self.db_of(attacker_id)), None)

    # ---------- 10: historical mode ----------

    def test_historical_mode_ignores_sessions_and_uses_the_configured_database(self):
        settings = Settings(db_path=self.legacy, simulate=simulate)
        self.assertFalse(settings.auth_enabled)
        client = self.client(create_app(settings))
        self.assertEqual(client.get("/health").json()["authentication"], "disabled")
        body = self.call(client, "GET", "/api/business/profile").json()
        self.assertEqual((body["state"], body["profile"]["business_name"]), ("saved", PROFILE.business_name))
        self.assertEqual(self.call(client, "POST", "/api/strategy/analyze", {}).status_code, 200)
        client.cookies.set(COOKIE, "nimporte-quoi")
        self.assertEqual(self.call(client, "GET", "/api/business/profile").status_code, 200)
        self.assertFalse(settings.users_dir.exists())

    def test_authentication_flag_comes_from_the_environment(self):
        self.assertFalse(settings_from_env({}).auth_enabled)
        self.assertFalse(settings_from_env({"SHOPPILOT_AUTH": "0"}).auth_enabled)
        self.assertTrue(settings_from_env({"SHOPPILOT_AUTH": "1"}).auth_enabled)
        demo = settings_from_env({"SHOPPILOT_AUTH": "1", "SHOPPILOT_DEMO": "1"})
        self.assertEqual(demo.users_dir, ROOT / "data" / "users_demo")
        for bad in ("yes", "true", "2"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                settings_from_env({"SHOPPILOT_AUTH": bad})


if __name__ == "__main__":
    unittest.main()
