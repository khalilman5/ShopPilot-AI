"""/api/auth routes (phase B2), with TestClient and temporary databases only."""

import gc
import hashlib
import json
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

try:
    from fastapi.testclient import TestClient

    from api.main import create_app
    from api.settings import ROOT, Settings, settings_from_env
    HAVE_FASTAPI = True
except ImportError:  # pragma: no cover - depends on the environment
    HAVE_FASTAPI = False

from api.auth.storage import AuthStore

SECRET = "Correct-Horse-42"
COOKIE = "shoppilot_session"


def sha(path: Path):
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None


def user_databases(folder: Path) -> dict[str, str]:
    """Name and SHA-256 of every file of a users folder (read only; empty if the folder is absent)."""
    if not folder.is_dir():
        return {}
    return {path.name: sha(path) for path in sorted(folder.iterdir()) if path.is_file()}


@unittest.skipUnless(HAVE_FASTAPI, "FastAPI non installé (requirements-api.txt)")
class AuthApiTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.settings = Settings(db_path=self.tmp / "shop.db")
        self.app = create_app(self.settings)

        def cleanup():
            gc.collect()
            shutil.rmtree(self.tmp, ignore_errors=True)

        self.addCleanup(cleanup)

    def client(self):
        client = TestClient(self.app, raise_server_exceptions=False)
        self.addCleanup(client.close)
        return client

    def register(self, client, email="amal@example.ma", name="Amal", password=SECRET):
        return client.post("/api/auth/register", json={"name": name, "email": email, "password": password})

    def count(self, table):
        with closing(sqlite3.connect(self.settings.auth_db_path)) as connection:
            return connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]

    def assertNoSecrets(self, response, token=None):
        text = response.text
        for secret in (SECRET, "scrypt$", "password", "token_hash", token):
            if secret:
                self.assertNotIn(secret, text)

    # ---------- configuration ----------

    def test_auth_database_lives_next_to_the_shop_database(self):
        self.assertEqual(self.settings.auth_db_path, self.tmp / "auth.db")
        self.assertEqual(self.settings.users_dir, self.tmp / "users")
        self.assertFalse(self.settings.cookie_secure)
        main = settings_from_env({})
        self.assertEqual(main.auth_db_path, ROOT / "data" / "auth.db")
        self.assertEqual(main.users_dir, ROOT / "data" / "users")
        demo = settings_from_env({"SHOPPILOT_DEMO": "1"})
        self.assertEqual(demo.auth_db_path, ROOT / "data" / "auth_demo.db")
        self.assertEqual(demo.users_dir, ROOT / "data" / "users_demo")
        self.assertTrue(settings_from_env({"SHOPPILOT_COOKIE_SECURE": "1"}).cookie_secure)

    # ---------- register ----------

    def test_register_creates_the_account_and_opens_a_session(self):
        client = self.client()
        response = self.register(client, email="  Amal@Example.MA ", name=" Amal  Bennani ")
        self.assertEqual(response.status_code, 201, response.text)
        body = response.json()
        self.assertEqual(body["status"], "ok")
        self.assertEqual(set(body["user"]), {"id", "name", "email"})
        self.assertEqual((body["user"]["name"], body["user"]["email"]), ("Amal Bennani", "amal@example.ma"))
        self.assertIsNone(body["error"])
        cookie = response.headers["set-cookie"]
        for part in (f"{COOKIE}=", "HttpOnly", "Path=/", "SameSite=lax", "Max-Age=604800"):
            self.assertIn(part, cookie)
        self.assertNotIn("Secure", cookie)
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertNoSecrets(response, client.cookies.get(COOKIE))
        self.assertEqual(client.get("/api/auth/me").json()["user"], body["user"])
        self.assertEqual(self.count("sessions"), 1)

    def test_secure_cookie_when_configured(self):
        self.app = create_app(Settings(db_path=self.tmp / "shop.db", cookie_secure=True))
        response = self.register(self.client())
        self.assertIn("Secure", response.headers["set-cookie"])

    def test_email_already_used_whatever_its_case(self):
        self.register(self.client())
        response = self.register(self.client(), email="AMAL@EXAMPLE.MA", name="Autre")
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["error"]["code"], "email_taken")
        self.assertEqual(response.json()["error"]["field"], "email")
        self.assertNotIn("set-cookie", response.headers)
        self.assertEqual(self.count("users"), 1)

    def test_invalid_fields_are_refused_with_the_field_to_correct(self):
        cases = [({"name": "Amal", "email": "amal@example.ma", "password": "court"}, "invalid_input", "password"),
                 ({"name": "Amal", "email": "amal@example.ma", "password": "x" * 129}, "invalid_input", "password"),
                 ({"name": "Amal", "email": "pas-un-email", "password": SECRET}, "invalid_input", "email"),
                 ({"name": "   ", "email": "amal@example.ma", "password": SECRET}, "invalid_input", "name"),
                 ({"email": "amal@example.ma", "password": SECRET}, "invalid_request", "name"),
                 ({"name": "Amal", "email": "a@b.ma", "password": SECRET, "role": "admin"}, "invalid_request", "role"),
                 ({"name": "Amal", "email": "a@b.ma", "password": "x" * 2000}, "invalid_request", "password")]
        client = self.client()
        for body, code, field in cases:
            with self.subTest(body=str(body)[:60]):
                response = client.post("/api/auth/register", json=body)
                self.assertEqual(response.status_code, 422)
                self.assertEqual(response.json()["error"]["code"], code)
                self.assertEqual(response.json()["error"]["field"], field)
                self.assertNotIn("set-cookie", response.headers)
        self.assertFalse(self.settings.auth_db_path.exists() and self.count("users"))

    # ---------- login ----------

    def test_login_opens_a_new_session(self):
        user = self.register(self.client()).json()["user"]
        client = self.client()
        response = client.post("/api/auth/login", json={"email": "AMAL@example.ma", "password": SECRET})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["user"], user)
        self.assertIn("HttpOnly", response.headers["set-cookie"])
        self.assertNoSecrets(response, client.cookies.get(COOKIE))
        self.assertEqual(client.get("/api/auth/me").json()["user"], user)
        self.assertEqual(self.count("sessions"), 2)

    def test_wrong_credentials_get_one_generic_answer(self):
        self.register(self.client())
        answers = []
        for email, password in (("amal@example.ma", "Wrong-Password-1"), ("inconnu@example.ma", SECRET),
                                ("pas-un-email", SECRET), ("amal@example.ma", "x" * 500)):
            response = self.client().post("/api/auth/login", json={"email": email, "password": password})
            self.assertEqual(response.status_code, 401)
            self.assertNotIn("set-cookie", response.headers)
            answers.append(response.json())
        self.assertTrue(all(answer == answers[0] for answer in answers))
        self.assertEqual(answers[0]["error"], {"code": "invalid_credentials",
                                               "message": "Email ou mot de passe incorrect.", "field": None})

    def test_login_purges_expired_sessions(self):
        user_id = self.register(self.client()).json()["user"]["id"]
        store = AuthStore(self.settings.auth_db_path)
        store.create_session(user_id, ttl=timedelta(hours=1), now=datetime.now(timezone.utc) - timedelta(days=1))
        self.assertEqual(self.count("sessions"), 2)
        self.client().post("/api/auth/login", json={"email": "amal@example.ma", "password": SECRET})
        self.assertEqual(self.count("sessions"), 2)  # The expired one is gone, the new one is added

    def test_login_in_the_same_browser_replaces_its_previous_session(self):
        client = self.client()
        self.register(client)
        first = client.cookies.get(COOKIE)
        client.post("/api/auth/login", json={"email": "amal@example.ma", "password": SECRET})
        self.assertNotEqual(client.cookies.get(COOKIE), first)
        self.assertIsNone(AuthStore(self.settings.auth_db_path).get_session(first))
        self.assertEqual(self.count("sessions"), 1)

    # ---------- me ----------

    def test_me_without_session_is_401(self):
        response = self.client().get("/api/auth/me")
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["error"]["code"], "unauthorized")
        self.assertIsNone(response.json()["user"])
        self.assertNotIn("set-cookie", response.headers)

    def test_me_with_an_unknown_token_is_401_and_clears_the_cookie(self):
        client = self.client()
        client.cookies.set(COOKIE, "jeton-invente")
        response = client.get("/api/auth/me")
        self.assertEqual(response.status_code, 401)
        self.assertIn(f'{COOKIE}=""', response.headers["set-cookie"])
        self.assertIn("Max-Age=0", response.headers["set-cookie"])

    def test_expired_session_is_refused_and_deleted(self):
        user_id = self.register(self.client()).json()["user"]["id"]
        store = AuthStore(self.settings.auth_db_path)
        token, _ = store.create_session(user_id, ttl=timedelta(hours=1),
                                        now=datetime.now(timezone.utc) - timedelta(hours=2))
        client = self.client()
        client.cookies.set(COOKIE, token)
        response = client.get("/api/auth/me")
        self.assertEqual(response.status_code, 401)
        self.assertIsNone(store.get_session(token, now=datetime.now(timezone.utc) - timedelta(hours=2)))

    # ---------- logout ----------

    def test_logout_revokes_the_session_and_clears_the_cookie(self):
        client = self.client()
        self.register(client)
        token = client.cookies.get(COOKIE)
        response = client.post("/api/auth/logout")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok", "user": None, "error": None})
        cookie = response.headers["set-cookie"]
        for part in (f'{COOKIE}=""', "Max-Age=0", "HttpOnly", "Path=/", "SameSite=lax"):
            self.assertIn(part, cookie)
        self.assertIsNone(client.cookies.get(COOKIE))
        self.assertEqual(client.get("/api/auth/me").status_code, 401)
        # The old token is revoked on the server, not only removed from the browser.
        replay = self.client()
        replay.cookies.set(COOKIE, token)
        self.assertEqual(replay.get("/api/auth/me").status_code, 401)

    def test_logout_keeps_the_other_sessions(self):
        laptop, phone = self.client(), self.client()
        self.register(laptop)
        phone.post("/api/auth/login", json={"email": "amal@example.ma", "password": SECRET})
        laptop.post("/api/auth/logout")
        self.assertEqual(laptop.get("/api/auth/me").status_code, 401)
        self.assertEqual(phone.get("/api/auth/me").status_code, 200)
        self.assertEqual(self.count("sessions"), 1)

    def test_logout_without_or_with_a_dead_session_still_clears_the_cookie(self):
        for token in (None, "jeton-invente"):
            client = self.client()
            if token:
                client.cookies.set(COOKIE, token)
            response = client.post("/api/auth/logout")
            self.assertEqual(response.status_code, 200)
            self.assertIn("Max-Age=0", response.headers["set-cookie"])

    # ---------- safety ----------

    def test_no_sensitive_data_in_any_answer_or_the_contract(self):
        client = self.client()
        responses = [self.register(client)]
        token = client.cookies.get(COOKIE)
        responses += [client.get("/api/auth/me"),
                      client.post("/api/auth/login", json={"email": "amal@example.ma", "password": SECRET}),
                      client.post("/api/auth/login", json={"email": "amal@example.ma", "password": "Wrong-Password-1"}),
                      self.register(self.client()), client.post("/api/auth/logout")]
        for response in responses:
            with self.subTest(url=str(response.url), status=response.status_code):
                self.assertNoSecrets(response, token)
                self.assertNotIn(str(self.tmp), response.text)
        spec = json.dumps(self.app.openapi()["components"]["schemas"]["AuthUser"]["properties"])
        self.assertNotIn("password", spec)

    def test_existing_routes_and_health_are_unchanged(self):
        client = self.client()
        self.register(client)
        self.assertEqual(client.get("/health").json()["authentication"], "disabled")  # Routes unprotected here
        self.assertEqual(client.get("/api/business/options").status_code, 200)

    def test_real_project_databases_are_never_touched(self):
        data = ROOT / "data"
        names = ("shoppilot.db", "shoppilot_demo.db", "auth.db", "auth_demo.db")
        before = {name: sha(data / name) for name in names}
        users_before = user_databases(data / "users")  # Real accounts may already exist: left as they are
        client = self.client()
        self.register(client)
        client.post("/api/auth/login", json={"email": "amal@example.ma", "password": SECRET})
        client.get("/api/auth/me")
        client.post("/api/auth/logout")
        self.assertEqual(before, {name: sha(data / name) for name in names})
        self.assertEqual(users_before, user_databases(data / "users"))  # Nothing added, removed or changed
        self.assertFalse(self.settings.users_dir.exists())  # B3 creates the per-user databases


if __name__ == "__main__":
    unittest.main()
