import tempfile
import unittest
from pathlib import Path
from sqlite3 import OperationalError
from unittest.mock import patch
from uuid import UUID, uuid4

from fastapi.testclient import TestClient

from app.main import create_app


URL = "/api/business/profile"
PROFILE = {
    "business_name": "Café du Port",
    "industry": "Food & beverage",
    "location": "Casablanca",
    "target_audience": "Local commuters",
    "marketing_objective": "Increase foot traffic",
    "marketing_budget": 1250.99,
    "currency": "MAD",
    "preferred_language": "Français",
    "description": "Fresh coffee daily.",
}


class ProfileTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.path = Path(directory) / "data" / "profiles.sqlite3"
        self.client = self.enterContext(TestClient(create_app(self.path)))

    def test_health_and_docs(self):
        self.assertEqual(self.client.get("/api/health").json()["status"], "ok")
        self.assertEqual(self.client.get("/docs").status_code, 200)
        paths = self.client.get("/openapi.json").json()["paths"]
        self.assertIn("post", paths[URL])
        self.assertTrue({"get", "put"} <= paths[URL + "/{profile_id}"].keys())

    def test_cors_for_local_browser(self):
        for origin in ("http://localhost:5173", "http://127.0.0.1:5173"):
            for method in ("GET", "POST", "PUT"):
                response = self.client.options(URL, headers={
                    "Origin": origin,
                    "Access-Control-Request-Method": method,
                    "Access-Control-Request-Headers": "content-type",
                })
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.headers["access-control-allow-origin"], origin)
        response = self.client.get("/api/health", headers={"Origin": "https://example.org"})
        self.assertNotIn("access-control-allow-origin", response.headers)

    def test_create_read_update_and_reopen(self):
        created = self.client.post(URL, json=PROFILE)
        self.assertEqual(created.status_code, 201)
        profile_id = created.json()["id"]
        self.assertEqual(UUID(profile_id).version, 4)
        url = f"{URL}/{profile_id}"
        self.assertEqual(self.client.get(url).json(), {**PROFILE, "id": profile_id})

        changed = {**PROFILE, "business_name": "مقهى", "marketing_budget": 0, "currency": "EUR"}
        del changed["description"]
        updated = self.client.put(url, json=changed)
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.json(), {**changed, "id": profile_id, "description": None})
        with TestClient(create_app(self.path)) as reopened:
            self.assertEqual(reopened.get(url).json(), updated.json())

    def test_separate_records_and_trimming(self):
        first = self.client.post(URL, json=PROFILE).json()
        data = {**PROFILE, "business_name": "  Sam's shop  ", "description": "  "}
        second = self.client.post(URL, json=data).json()
        self.assertNotEqual(first["id"], second["id"])
        self.assertEqual(second["business_name"], "Sam's shop")
        self.assertIsNone(second["description"])
        self.assertEqual(self.client.get(f"{URL}/{first['id']}").json(), first)

    def test_missing_or_invalid_fields(self):
        for field in PROFILE.keys() - {"description"}:
            with self.subTest(missing=field):
                data = PROFILE.copy()
                del data[field]
                self.assertEqual(self.client.post(URL, json=data).status_code, 422)
            with self.subTest(blank=field):
                data = {**PROFILE, field: "   "}
                self.assertEqual(self.client.post(URL, json=data).status_code, 422)
        for invalid in (
            {"currency": "XYZ"}, {"industry": 7}, {"description": "x" * 501},
            {"id": str(uuid4())}, {"marketing_budget": -1}, {"marketing_budget": True},
            {"marketing_budget": 12.345}, {"marketing_budget": "NaN"},
            {"marketing_budget": "1e10"}, {"marketing_budget": "not a number"},
        ):
            with self.subTest(invalid=invalid):
                response = self.client.post(URL, json={**PROFILE, **invalid})
                self.assertEqual(response.status_code, 422)

    def test_invalid_update_preserves_profile(self):
        created = self.client.post(URL, json=PROFILE).json()
        url = f"{URL}/{created['id']}"
        response = self.client.put(url, json={**PROFILE, "industry": ""})
        self.assertEqual(response.status_code, 422)
        self.assertEqual(self.client.get(url).json(), created)

    def test_storage_error_returns_a_retryable_message(self):
        with patch("app.database.sqlite.sqlite3.connect", side_effect=OperationalError("busy")):
            response = self.client.post(URL, json=PROFILE)
        self.assertEqual(response.status_code, 503)
        self.assertIn("retry", response.json()["detail"])

    def test_invalid_and_unknown_profile_ids(self):
        for profile_id, status in (("invalid", 422), (uuid4(), 404)):
            url = f"{URL}/{profile_id}"
            self.assertEqual(self.client.get(url).status_code, status)
            self.assertEqual(self.client.put(url, json=PROFILE).status_code, status)
            self.assertEqual(self.client.get(url).status_code, status)
