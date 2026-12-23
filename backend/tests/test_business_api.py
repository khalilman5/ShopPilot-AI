"""Phase 5a: Business Management routes (/api/business, Part 1).

Temporary databases and a fake Olist simulation only: data/shoppilot.db is never
opened, no network, no key. Skipped when FastAPI is not installed.
"""

import gc
import hashlib
import json
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from strategy import storage
from strategy.channels import select_channels
from strategy.models import BUSINESS_TYPES, CHANNELS, OBJECTIVES, TEXT_LIMITS, BusinessProfile
from strategy.profile import (
    BUSINESS_TYPE_LABELS, CHANNEL_LABELS, OBJECTIVE_LABELS, profile_from_dict, profile_to_dict,
)
from tests.test_strategy_campaign import answer
from tests.test_llm_adapter import FakeSDK
from tests.test_strategy_service import PROFILE, A, B, row, simulate

try:
    from fastapi.testclient import TestClient
    from api.main import create_app
    from api.settings import Settings
    HAVE_FASTAPI = True
except ImportError:  # pragma: no cover - depends on the environment
    HAVE_FASTAPI = False

ROOT = Path(__file__).resolve().parents[1]
MAIN_DB = ROOT / "data" / "shoppilot.db"
OUTSIDER = "c" * 32

PROFILE_BODY = {
    "business_name": "Boutique Amal", "city": "Berkane", "business_type": "fashion",
    "sector": None, "description": None, "preferred_language": "fr",
    "objectives": ["increase_sales", "clear_stock"],
    "objective_weights": {"increase_sales": 8, "clear_stock": 5},
    "budget_mad": 0, "available_minutes": 120, "available_channels": ["instagram", "whatsapp"],
    "target_customers": None, "target_customers_basis": "assumption",
    "has_physical_store": True, "has_customer_contacts": None,
}


def product(pid, name="Sac rose", stock=6, price=180.0, views=None, likes=None,
            comments=None, shares=None):
    return {"product_id": pid, "name": name, "stock_quantity": stock, "price": price,
            "instagram_views": views, "instagram_likes": likes,
            "instagram_comments": comments, "instagram_shares": shares}


def sha(path):
    path = Path(path)
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None


def tables(path):
    with closing(sqlite3.connect(f"{Path(path).resolve().as_uri()}?mode=ro", uri=True)) as c:
        return {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}


@unittest.skipUnless(HAVE_FASTAPI, "FastAPI non installé (requirements-api.txt)")
class BusinessApiTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.main_db_before = sha(MAIN_DB)

    @classmethod
    def tearDownClass(cls):
        assert sha(MAIN_DB) == cls.main_db_before, "data/shoppilot.db was modified"

    def folder(self):
        folder = Path(tempfile.mkdtemp())

        def cleanup():
            gc.collect()
            shutil.rmtree(folder, ignore_errors=True)

        self.addCleanup(cleanup)
        return folder

    def make_db(self, profile=PROFILE, rows=(row(A, "Sac rose", 6), row(B, "Sac noir", 4)),
                inventory_table=True):
        path = self.folder() / "shop.db"
        if inventory_table:
            storage.init_db(path)
        if profile is not None:
            storage.save_profile(profile_to_dict(profile), path)
        if rows:
            storage.save_inventory(list(rows), path)
        gc.collect()
        return path

    def client(self, db=None, simulation=simulate, **values):
        settings = Settings(db_path=db or self.make_db(), simulate=simulation, **values)
        return TestClient(create_app(settings), raise_server_exceptions=False)

    def put(self, client, path, body):
        response = client.put(path, json=body)
        gc.collect()  # Windows: release SQLite files before the next check
        return response

    # ---------- options ----------

    def test_options_come_from_the_existing_constants(self):
        body = self.client().get("/api/business/options").json()
        self.assertEqual(body["status"], "ok")
        self.assertEqual([(c["value"], c["label"]) for c in body["business_types"]],
                         [(v, BUSINESS_TYPE_LABELS[v]) for v in BUSINESS_TYPES])
        self.assertEqual([(c["value"], c["label"]) for c in body["objectives"]],
                         [(v, OBJECTIVE_LABELS[v]) for v in OBJECTIVES])
        self.assertEqual([(c["value"], c["label"]) for c in body["channels"]],
                         [(v, CHANNEL_LABELS[v]) for v in CHANNELS])
        self.assertEqual([c["value"] for c in body["languages"]], ["fr", "ary"])
        self.assertEqual(body["text_limits"], TEXT_LIMITS)
        self.assertEqual(body["simulation_weeks"], ["2018-06-16", "2018-06-23"])
        defaults = BusinessProfile("x")
        self.assertEqual(body["profile_defaults"]["objectives"], list(defaults.objectives))
        self.assertEqual(body["profile_defaults"]["available_minutes"], defaults.available_minutes)
        self.assertEqual(body["profile_defaults"]["budget_mad"], defaults.budget_mad)

    # ---------- profile ----------

    def test_profile_not_saved_is_reported_without_creating_anything(self):
        missing = self.folder() / "absent.db"
        response = self.client(missing).get("/api/business/profile")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual((body["state"], body["profile"]), ("not_saved", None))
        self.assertFalse(missing.exists())
        db = self.make_db(profile=None)
        before = sha(db)
        self.assertEqual(self.client(db).get("/api/business/profile").json()["state"], "not_saved")
        self.assertEqual(sha(db), before)

    def test_unreadable_profile_is_reported_not_replaced(self):
        db = self.make_db()
        with closing(sqlite3.connect(db)) as c, c:
            c.execute("UPDATE business_profile SET profile_json = ?", ('{"version": 9}',))
        gc.collect()
        before = sha(db)
        body = self.client(db).get("/api/business/profile").json()
        self.assertEqual((body["status"], body["state"], body["profile"]), ("ok", "unreadable", None))
        self.assertIn("illisible", body["message"])
        self.assertNotIn("version", body["message"])  # no technical detail for the merchant
        self.assertEqual(sha(db), before)

    def test_put_profile_round_trip_and_used_by_the_strategy_agent(self):
        db = self.make_db(profile=None)
        client = self.client(db)
        response = self.put(client, "/api/business/profile", PROFILE_BODY)
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["state"], "saved")
        self.assertIsNotNone(body["updated_at"])
        expected = profile_to_dict(profile_from_dict({"version": 1, **PROFILE_BODY}))
        self.assertEqual(body["profile"], json.loads(json.dumps(expected)))
        self.assertEqual(client.get("/api/business/profile").json()["profile"], body["profile"])
        self.assertEqual(body["missing_information"], ["secteur", "description", "clientèle visée"])
        self.assertEqual(profile_from_dict(storage.load_profile(db)).business_name, "Boutique Amal")
        analysis = client.post("/api/strategy/analyze", json={})
        self.assertEqual(analysis.status_code, 200)
        evidence = json.dumps(analysis.json()["report"]["context"], ensure_ascii=False)
        self.assertIn("Berkane", evidence)

    def test_put_profile_creates_the_database_on_first_save(self):
        db = self.folder() / "new" / "shop.db"
        response = self.put(self.client(db), "/api/business/profile", PROFILE_BODY)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertTrue(db.exists())

    def test_invalid_profiles_get_the_existing_french_message_and_write_nothing(self):
        db = self.make_db()
        before = sha(db)
        client = self.client(db)
        cases = [
            ({"budget_mad": -1}, "budget_mad", "Le budget doit être un nombre positif ou nul."),
            ({"available_minutes": -15}, "available_minutes", "Le temps disponible doit être un"),
            ({"business_name": "  "}, "business_name", "Le nom de la boutique est obligatoire"),
            ({"business_name": "x" * 121}, "business_name", "120 caractères maximum"),
            ({"description": "x" * 501}, "description", "500 caractères"),
            ({"objectives": []}, "objectives", "Sélectionnez au moins un objectif"),
            ({"objectives": ["increase_sales", "increase_sales"]}, "objectives", "sans doublon"),
            ({"objective_weights": {"increase_sales": 0, "clear_stock": 0}}, "objective_weights",
             "L'importance des objectifs n'est pas valide."),
            ({"objective_weights": {"increase_sales": 3}}, "objective_weights",
             "L'importance des objectifs n'est pas valide."),
            ({"available_channels": ["instagram", "instagram"]}, "available_channels",
             "La liste des canaux n'est pas valide."),
        ]
        for change, field, message in cases:
            with self.subTest(field=field, change=change):
                response = self.put(client, "/api/business/profile", {**PROFILE_BODY, **change})
                self.assertEqual(response.status_code, 422)
                error = response.json()["error"]
                self.assertEqual((error["code"], error["field"]), ("invalid_input", field))
                self.assertIn(message, error["message"])
        self.assertEqual(sha(db), before)

    def test_profile_types_are_strict_and_server_chosen_fields_refused(self):
        db = self.make_db()
        before = sha(db)
        client = self.client(db)
        cases = [({"available_minutes": 1.5}, "available_minutes"),
                 ({"available_minutes": True}, "available_minutes"),
                 ({"budget_mad": "100"}, "budget_mad"),
                 ({"has_physical_store": "oui"}, "has_physical_store"),
                 ({"business_type": "bakery"}, "business_type"),
                 ({"objectives": ["get_rich"]}, "objectives.0"),
                 ({"profile_id": "other"}, "profile_id"),
                 ({"db_path": "x.db"}, "db_path"),
                 ({"version": 2}, "version")]
        for change, field in cases:
            with self.subTest(field=field):
                response = self.put(client, "/api/business/profile", {**PROFILE_BODY, **change})
                self.assertEqual(response.status_code, 422)
                self.assertEqual(response.json()["error"],
                                 {"code": "invalid_request",
                                  "message": "Requête invalide : vérifiez les paramètres.",
                                  "field": field})
        missing = {k: v for k, v in PROFILE_BODY.items() if k != "business_name"}
        self.assertEqual(self.put(client, "/api/business/profile", missing).json()["error"]["field"],
                         "business_name")
        self.assertEqual(sha(db), before)

    def test_null_means_not_provided_and_empty_list_means_no_channel(self):
        client = self.client(self.make_db(profile=None))
        unknown = self.put(client, "/api/business/profile",
                           {**PROFILE_BODY, "available_channels": None}).json()["profile"]
        self.assertIsNone(unknown["available_channels"])
        none = self.put(client, "/api/business/profile",
                        {**PROFILE_BODY, "available_channels": []}).json()["profile"]
        self.assertEqual(none["available_channels"], [])
        weights = self.put(client, "/api/business/profile",
                           {**PROFILE_BODY, "objective_weights": None}).json()["profile"]
        self.assertEqual(weights["objective_weights"], BusinessProfile("x").objective_weights)

    def test_budget_is_saved_but_never_reaches_the_llm_context(self):
        client = self.client(self.make_db(profile=None))
        self.put(client, "/api/business/profile", {**PROFILE_BODY, "budget_mad": 4321})
        self.assertEqual(client.get("/api/business/profile").json()["profile"]["budget_mad"], 4321)
        from strategy.profile import profile_context
        context = profile_context(profile_from_dict({"version": 1, **PROFILE_BODY,
                                                     "budget_mad": 4321}))
        self.assertNotIn("4321", json.dumps(context))

    # ---------- channels ----------

    def test_channels_are_select_channels_and_match_the_strategy_report(self):
        db = self.make_db()
        client = self.client(db)
        body = client.get("/api/business/channels").json()
        self.assertEqual(body["status"], "ok")
        expected = select_channels(PROFILE)
        self.assertEqual([(c["channel_id"], c["level"], c["suitability_score"]) for c in body["channels"]],
                         [(r.channel_id, r.level, r.suitability_score) for r in expected.recommendations])
        self.assertEqual(body["notes"], list(expected.notes))
        self.assertEqual(body["priority_limit"], expected.priority_limit)
        report = client.post("/api/strategy/analyze", json={}).json()["report"]
        in_report = {c["channel_id"]: (c["level"], c["suitability_score"])
                     for c in report["brief"]["channels"]}
        for channel in body["channels"]:
            if channel["channel_id"] in in_report:
                self.assertEqual(in_report[channel["channel_id"]],
                                 (channel["level"], channel["suitability_score"]))

    def test_channel_errors(self):
        missing = self.folder() / "absent.db"
        self.assertEqual(self.client(missing).get("/api/business/channels").status_code, 404)
        self.assertFalse(missing.exists())
        no_profile = self.client(self.make_db(profile=None)).get("/api/business/channels")
        self.assertEqual((no_profile.status_code, no_profile.json()["error"]["code"]),
                         (409, "profile_missing"))
        db = self.make_db()
        with closing(sqlite3.connect(db)) as c, c:
            c.execute("UPDATE business_profile SET profile_json = '[]'")
        gc.collect()
        invalid = self.client(db).get("/api/business/channels")
        self.assertEqual((invalid.status_code, invalid.json()["error"]["code"]),
                         (409, "profile_invalid"))

    # ---------- catalogue: read ----------

    def test_catalogue_merges_saved_values_and_never_shows_the_olist_price(self):
        db = self.make_db(rows=(row(A, "Sac rose", 0),))
        body = self.client(db).get("/api/business/catalogue",
                                   params={"simulation_week": "2018-06-23"}).json()
        self.assertEqual((body["status"], body["simulation_week"]), ("ok", "2018-06-23"))
        self.assertTrue(body["notice"]["simulated_demand"])
        products = {p["product_id"]: p for p in body["products"]}
        self.assertEqual(list(products), [A, B])
        a, b = products[A], products[B]
        self.assertEqual((a["name"], a["stock_quantity"], a["price"], a["saved"]),
                         ("Sac rose", 0, 180.0, True))  # 0 = out of stock, kept as 0
        self.assertFalse(a["name_is_default"])
        self.assertEqual((b["stock_quantity"], b["price"], b["saved"]), (None, None, False))
        self.assertTrue(b["name_is_default"])  # simulate() has an Olist price of 200: not shown
        self.assertEqual(b["category"], "fashion_bags_accessories")
        self.assertEqual(body["excluded"], [])

    def test_catalogue_reads_never_create_the_database_or_its_table(self):
        missing = self.folder() / "absent.db"
        body = self.client(missing).get("/api/business/catalogue").json()
        self.assertEqual(len(body["products"]), 2)
        self.assertFalse(missing.exists())
        db = self.make_db(rows=(), inventory_table=False)
        before = sha(db)
        self.assertEqual(self.client(db).get("/api/business/catalogue").status_code, 200)
        self.assertEqual(sha(db), before)
        self.assertNotIn("product_inventory", tables(db))

    def test_engagement_rate_and_invalid_saved_rows(self):
        db = self.make_db(rows=(product(A, views=200, likes=10, comments=4, shares=6) | {
            "category": "fashion_bags_accessories"},))
        with closing(sqlite3.connect(db)) as c, c:
            c.execute("INSERT INTO product_inventory (product_id, name, stock_quantity, "
                      "instagram_views, instagram_likes, instagram_comments, instagram_shares) "
                      "VALUES (?, ?, ?, ?, ?, ?, ?)", (B, "Sac noir", 3, 10, 50, 0, 0))
        gc.collect()
        products = {p["product_id"]: p for p in
                    self.client(db).get("/api/business/catalogue").json()["products"]}
        self.assertEqual(products[A]["engagement_rate"], 10.0)
        self.assertIsNone(products[A]["issue"])
        self.assertIsNone(products[B]["engagement_rate"])
        self.assertIn("dépasse le nombre de vues", products[B]["issue"])

    def test_saved_products_without_forecast_sale_are_listed_apart(self):
        db = self.make_db()
        body = self.client(db, simulation=lambda w: simulate(w, (8.0, 0.0))).get(
            "/api/business/catalogue").json()
        self.assertEqual([p["product_id"] for p in body["products"]], [A])
        self.assertEqual([(p["product_id"], p["stock_quantity"]) for p in body["excluded"]], [(B, 4)])

    # ---------- catalogue: write ----------

    def test_put_catalogue_saves_and_is_used_by_the_strategy_agent(self):
        db = self.make_db(rows=(), inventory_table=False)
        client = self.client(db)
        old = client.post("/api/strategy/analyze", json={}).json()["report"]["report_id"]
        response = self.put(client, "/api/business/catalogue", {"rows": [
            product(A, "Sac rose", 0), product(B, "Sac noir", 9, views=100, likes=5,
                                              comments=1, shares=0)]})
        self.assertEqual(response.status_code, 200, response.text)
        products = {p["product_id"]: p for p in response.json()["products"]}
        self.assertEqual((products[A]["stock_quantity"], products[B]["engagement_rate"]), (0, 6.0))
        self.assertEqual(storage.load_inventory([A], db)[A]["category"], "fashion_bags_accessories")
        report = client.post("/api/strategy/analyze", json={}).json()["report"]
        self.assertNotEqual(report["report_id"], old)
        self.assertEqual(report["selected_product_id"], B)  # A is out of stock: not promoted
        assessed = {p["product_id"]: p for p in report["diagnosis"]["products"]}
        self.assertFalse(assessed[A]["eligible_for_promotion"])
        sdk = FakeSDK(answer())
        stale = self.client(db, gemini_client_factory=lambda: sdk, llm_configured=True).post(
            "/api/strategy/campaign", json={"expected_report_id": old})
        self.assertEqual((stale.status_code, stale.json()["error"]["code"]), (409, "report_outdated"))
        self.assertEqual(sdk.requests, [])

    def test_put_catalogue_is_all_or_nothing(self):
        db = self.make_db()
        before = sha(db)
        client = self.client(db)
        cases = [
            ([product(A, stock=2), product(B, stock=-1)], "rows.1", "le stock doit être"),
            ([product(A, stock=2), product(B, price=-5.0)], "rows.1", "le prix doit être"),
            ([product(A, name=None)], "rows.0", "le nom est obligatoire"),
            ([product(A, name="  ")], "rows.0", "le nom est obligatoire"),
            ([product(A, views=10, likes=50, comments=0, shares=0)], "rows.0", "dépasse"),
            ([product(A), product(OUTSIDER)], "rows.1.product_id", "ne fait pas partie"),
            ([product(A), product(A, stock=1)], "rows.1.product_id", "plusieurs fois"),
        ]
        for rows, field, message in cases:
            with self.subTest(field=field, message=message):
                response = self.put(client, "/api/business/catalogue", {"rows": rows})
                self.assertEqual(response.status_code, 422)
                error = response.json()["error"]
                self.assertEqual((error["code"], error["field"]), ("invalid_input", field))
                self.assertIn(message, error["message"])
        self.assertEqual(sha(db), before)
        self.assertEqual(storage.load_inventory([A, B], db)[B]["stock_quantity"], 4)

    def test_products_outside_the_week_are_refused(self):
        db = self.make_db()
        before = sha(db)
        response = self.put(self.client(db, simulation=lambda w: simulate(w, (8.0, 0.0))),
                            "/api/business/catalogue", {"rows": [product(B, stock=1)]})
        self.assertEqual(response.status_code, 422)  # B has no forecast sale this week
        self.assertEqual(response.json()["error"]["field"], "rows.0.product_id")
        self.assertEqual(sha(db), before)

    def test_catalogue_types_are_strict_and_category_is_never_sent(self):
        db = self.make_db()
        before = sha(db)
        client = self.client(db)
        for change, field in (({"category": "x"}, "rows.0.category"),
                              ({"stock_quantity": True}, "rows.0.stock_quantity"),
                              ({"stock_quantity": 1.5}, "rows.0.stock_quantity"),
                              ({"price": "180"}, "rows.0.price"),
                              ({"product_id": ""}, "rows.0.product_id")):
            with self.subTest(field=field):
                response = self.put(client, "/api/business/catalogue",
                                    {"rows": [{**product(A), **change}]})
                self.assertEqual(response.status_code, 422)
                self.assertEqual(response.json()["error"]["code"], "invalid_request")
                self.assertEqual(response.json()["error"]["field"], field)
        bad_week = self.put(client, "/api/business/catalogue",
                            {"simulation_week": "2020-01-01", "rows": []})
        self.assertEqual(bad_week.json()["error"]["field"], "simulation_week")
        self.assertEqual(client.get("/api/business/catalogue",
                                    params={"simulation_week": "2020-01-01"}).status_code, 422)
        self.assertEqual(sha(db), before)

    def test_null_stays_unknown_and_empty_rows_write_nothing(self):
        db = self.make_db(rows=(row(A, "Sac rose", 6),))
        client = self.client(db)
        response = self.put(client, "/api/business/catalogue",
                            {"rows": [product(A, stock=None, price=None)]})
        self.assertEqual(response.status_code, 200)
        saved = storage.load_inventory([A], db)[A]
        self.assertEqual((saved["stock_quantity"], saved["price"]), (None, None))
        missing = self.folder() / "absent.db"
        empty = self.put(self.client(missing), "/api/business/catalogue", {"rows": []})
        self.assertEqual(empty.status_code, 200)
        self.assertFalse(missing.exists())

    def test_simulation_failure_is_a_503_and_writes_nothing(self):
        db = self.make_db()
        before = sha(db)

        def broken(week):
            raise RuntimeError("SECRET path C:/model")

        client = self.client(db, simulation=broken)
        with self.assertLogs("shoppilot.business.service", "ERROR"):
            read = client.get("/api/business/catalogue")
        with self.assertLogs("shoppilot.business.service", "ERROR"):
            write = self.put(client, "/api/business/catalogue", {"rows": [product(A)]})
        for response in (read, write):
            self.assertEqual(response.status_code, 503)
            self.assertEqual(response.json()["error"]["code"], "simulation_unavailable")
            self.assertNotIn("SECRET", response.text)
        self.assertEqual(sha(db), before)

    # ---------- API ----------

    def test_cors_allows_put_for_the_configured_origin_only(self):
        client = self.client(cors_origins=("http://localhost:5173",))
        allowed = client.options("/api/business/profile", headers={
            "Origin": "http://localhost:5173", "Access-Control-Request-Method": "PUT",
            "Access-Control-Request-Headers": "Content-Type"})
        self.assertEqual(allowed.status_code, 200)
        self.assertIn("PUT", allowed.headers.get("access-control-allow-methods", ""))
        self.assertNotIn("DELETE", allowed.headers.get("access-control-allow-methods", ""))
        other = client.options("/api/business/profile", headers={
            "Origin": "https://evil.example", "Access-Control-Request-Method": "PUT"})
        self.assertIsNone(other.headers.get("access-control-allow-origin"))

    def test_no_product_creation_or_deletion_route(self):
        client = self.client()
        self.assertEqual(client.post("/api/business/catalogue", json={"rows": []}).status_code, 405)
        self.assertEqual(client.delete("/api/business/catalogue").status_code, 405)
        spec = create_app(Settings(db_path=Path("data/x.db"))).openapi()
        business = {p: sorted(m) for p, m in spec["paths"].items() if p.startswith("/api/business")}
        self.assertEqual(business, {"/api/business/catalogue": ["get", "put"],
                                    "/api/business/channels": ["get"],
                                    "/api/business/options": ["get"],
                                    "/api/business/profile": ["get", "put"]})

    def test_profile_id_is_chosen_by_the_server(self):
        db = self.make_db(profile=None)
        client = self.client(db, profile_id="shop-2")
        self.put(client, "/api/business/profile", PROFILE_BODY)
        self.assertIsNone(storage.load_profile(db))  # "default" untouched
        self.assertEqual(storage.load_profile(db, "shop-2")["business_name"], "Boutique Amal")
        self.assertEqual(client.get("/api/business/profile").json()["state"], "saved")


if __name__ == "__main__":
    unittest.main()
