"""BusinessSnapshot: read-only, provenance-aware view of the SQLite data, and its bridge."""

import gc
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from pydantic import ValidationError

from business_data.snapshot import BusinessSnapshot, _connect_read_only, read_business_snapshot
from strategy.inventory import apply_saved_inventory
from strategy.models import BusinessProfile, ProductCandidate
from strategy.pipeline import StrategyInputError, run_strategy
from strategy.profile import profile_to_dict
from strategy.sources import request_from_snapshot, saved_rows
from strategy.storage import init_db, load_inventory, save_inventory, save_profile
from test_gemini import nom_commercial

ROOT = Path(__file__).resolve().parents[1]
READ_AT = datetime(2026, 12, 22, 16, 0, tzinfo=timezone.utc)
A, B, C = "a" * 32, "b" * 32, "c" * 32


def profile(**values):
    base = dict(business_name="Boutique Démo", objectives=("increase_sales",),
                objective_weights={"increase_sales": 5}, budget_mad=2000.0,
                available_minutes=450, city="Rabat", business_type="fashion",
                available_channels=("instagram",), has_physical_store=False)
    base.update(values)
    return BusinessProfile(**base)


ROWS = [
    {"product_id": A, "name": "Sac rose", "stock_quantity": 12, "price": 250.0,
     "category": "fashion_bags_accessories", "instagram_views": 1000, "instagram_likes": 85,
     "instagram_comments": 10, "instagram_shares": 8},
    {"product_id": B, "name": f"Produit {B}", "stock_quantity": None, "price": 49.9,
     "category": "fashion_bags_accessories", "instagram_views": None, "instagram_likes": None,
     "instagram_comments": None, "instagram_shares": None},
    {"product_id": C, "name": "Sac noir", "stock_quantity": 0, "price": None,
     "category": "fashion_bags_accessories", "instagram_views": 0, "instagram_likes": 0,
     "instagram_comments": 0, "instagram_shares": 0},
]


class Database:
    """Temporary database written with the application's own storage functions."""

    def __init__(self, test, prof=None, rows=ROWS, with_profile=True):
        self.dir = Path(tempfile.mkdtemp())
        test.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.path = self.dir / "shoppilot.db"
        init_db(self.path)
        save_inventory(rows, self.path)
        if with_profile:
            save_profile(profile_to_dict(prof or profile()), self.path)
        gc.collect()  # storage.py leaves connections to the garbage collector

    def execute(self, sql, *args):
        connection = sqlite3.connect(self.path)
        try:
            connection.execute(sql, args)
            connection.commit()
        finally:
            connection.close()


def snapshot(db):
    return read_business_snapshot(db.path, read_at=READ_AT)


class ConstructionTests(unittest.TestCase):

    def test_snapshot_restates_the_stored_data(self):
        snap = snapshot(Database(self))
        self.assertEqual(snap.tables, ("business_profile", "product_inventory"))
        self.assertEqual([p.product_id for p in snap.products], [A, B, C])
        a = snap.product(A)
        self.assertEqual((a.name, a.stock.value, a.price.amount, a.category),
                         ("Sac rose", 12, 250.0, "fashion_bags_accessories"))
        self.assertEqual((a.instagram.views.value, a.instagram.shares.value), (1000, 8))
        self.assertTrue(a.instagram.complete)
        self.assertRegex(a.updated_at, r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")
        self.assertEqual(snap.profile.data["business_name"], "Boutique Démo")
        self.assertTrue(snap.profile.valid)
        self.assertIsNotNone(snap.profile.updated_at)
        self.assertEqual(snap.coverage.products, 3)
        self.assertEqual((snap.coverage.stock_known, snap.coverage.price_known,
                          snap.coverage.commercial_name_known, snap.coverage.instagram_complete),
                         (2, 2, 2, 2))
        self.assertEqual(snap.source_database, "shoppilot.db")

    def test_unknown_stays_distinct_from_zero(self):
        snap = snapshot(Database(self))
        unknown, zero = snap.product(B), snap.product(C)
        self.assertEqual((unknown.stock.value, unknown.stock.status), (None, "unknown"))
        self.assertEqual((zero.stock.value, zero.stock.status), (0, "known"))
        self.assertEqual(unknown.instagram.views.status, "unknown")
        self.assertEqual((zero.instagram.views.value, zero.instagram.views.status), (0, "known"))
        self.assertFalse(unknown.instagram.complete)
        self.assertEqual((zero.price.amount, zero.price.status), (None, "unknown"))

    def test_currency_is_never_inferred(self):
        snap = snapshot(Database(self))
        for product in snap.products:
            self.assertIsNone(product.price.currency)
            self.assertEqual(product.price.currency_status, "not_recorded")
        self.assertIn("aucune devise", snap.currency_note)

    def test_names_are_classified_like_the_campaign_module(self):
        snap = snapshot(Database(self))
        self.assertEqual([p.name_kind for p in snap.products], ["commercial", "technical",
                                                                 "commercial"])
        for name in ("Sac rose", "", None, f"Produit {A}", f"Sac {A}"):
            kind = "commercial" if nom_commercial(name, A) else (
                "missing" if not (name or "").strip() else "technical")
            from business_data.snapshot import _name_kind
            self.assertEqual(_name_kind(name, A), kind)

    def test_simulated_and_actual_sales_are_never_mixed(self):
        snap = snapshot(Database(self))
        self.assertEqual(snap.actual_sales, "not_recorded")
        self.assertIn("simulation", snap.simulated_data)
        self.assertTrue(all(p.id_source == "olist_simulation_catalogue" for p in snap.products))
        text = snap.model_dump_json()
        for word in ("units_sold", "predicted", "forecast"):
            self.assertNotIn(word, text)

    def test_reading_is_deterministic(self):
        db = Database(self)
        self.assertEqual(snapshot(db).model_dump_json(), snapshot(db).model_dump_json())
        snap = snapshot(db)
        self.assertEqual(BusinessSnapshot.model_validate_json(snap.model_dump_json()), snap)


class ProfileProvenanceTests(unittest.TestCase):

    def fields(self, snap):
        return {f.name: f for f in snap.profile.fields}

    def test_declared_default_and_not_provided(self):
        snap = snapshot(Database(self, profile(budget_mad=0.0, sector=None)))
        f = self.fields(snap)
        self.assertEqual(f["business_name"].status, "declared")
        self.assertEqual(f["budget_mad"].status, "declared_or_default")  # 0.0 = model default
        self.assertEqual(f["available_minutes"].status, "declared")      # 450 != 120
        self.assertEqual(f["sector"].status, "not_provided")
        self.assertEqual(f["preferred_language"].status, "declared_or_default")

    def test_key_absent_from_storage_is_a_model_default(self):
        db = Database(self)
        data = profile_to_dict(profile())
        del data["available_minutes"]
        db.execute("UPDATE business_profile SET profile_json = ?", json.dumps(data))
        f = self.fields(snapshot(db))
        self.assertEqual((f["available_minutes"].status, f["available_minutes"].value),
                         ("model_default", 120))

    def test_invalid_profiles_are_reported_not_repaired(self):
        db = Database(self)
        db.execute("UPDATE business_profile SET profile_json = ?", "{pas du json")
        snap = snapshot(db)
        self.assertFalse(snap.profile.valid)
        self.assertIn("JSON illisible", snap.profile.validation_error)
        data = profile_to_dict(profile())
        data["budget_mad"] = -5
        db.execute("UPDATE business_profile SET profile_json = ?", json.dumps(data))
        snap = snapshot(db)
        self.assertFalse(snap.profile.valid)
        self.assertEqual(snap.profile.data["budget_mad"], -5)  # stored value, verbatim

    def test_missing_profile(self):
        snap = snapshot(Database(self, with_profile=False))
        self.assertIsNone(snap.profile)
        self.assertFalse(snap.coverage.profile_present)


class InvalidAndMissingDataTests(unittest.TestCase):

    def test_invalid_stored_values_are_flagged_with_their_raw_value(self):
        db = Database(self)
        db.execute("UPDATE product_inventory SET stock_quantity = -3, price = 'cher' "
                   "WHERE product_id = ?", A)
        product = snapshot(db).product(A)
        self.assertEqual((product.stock.status, product.stock.raw), ("invalid", -3))
        self.assertEqual((product.price.status, product.price.raw), ("invalid", "cher"))
        self.assertEqual(len(product.issues), 2)

    def test_missing_tables_give_an_empty_snapshot(self):
        directory = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, directory, ignore_errors=True)
        path = directory / "vide.db"
        sqlite3.connect(path).close()
        snap = read_business_snapshot(path, read_at=READ_AT)
        self.assertEqual((snap.tables, snap.profile, snap.products), ((), None, ()))

    def test_missing_file_is_an_error_and_is_not_created(self):
        directory = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, directory, ignore_errors=True)
        path = directory / "absente.db"
        with self.assertRaises(FileNotFoundError):
            read_business_snapshot(path)
        self.assertFalse(path.exists())
        self.assertEqual(list(directory.iterdir()), [])

    def test_naive_read_time_is_refused(self):
        with self.assertRaises(ValueError):
            read_business_snapshot(Database(self).path, read_at=datetime(2026, 12, 22))

    def test_snapshot_is_strict_and_frozen(self):
        snap = snapshot(Database(self))
        data = json.loads(snap.model_dump_json())
        data["products"][0]["price"]["currency"] = "MAD"
        with self.assertRaises(ValidationError):
            BusinessSnapshot.model_validate_json(json.dumps(data))
        with self.assertRaises(ValidationError):
            snap.actual_sales = "recorded"


class ReadOnlyTests(unittest.TestCase):

    def test_database_bytes_and_files_are_unchanged(self):
        db = Database(self)
        before = (hashlib.sha256(db.path.read_bytes()).hexdigest(), db.path.stat().st_mtime_ns,
                  sorted(p.name for p in db.dir.iterdir()))
        for _ in range(3):
            snapshot(db)
        after = (hashlib.sha256(db.path.read_bytes()).hexdigest(), db.path.stat().st_mtime_ns,
                 sorted(p.name for p in db.dir.iterdir()))
        self.assertEqual(before, after)

    def test_connection_cannot_write(self):
        db = Database(self)
        connection = _connect_read_only(db.path)
        try:
            with self.assertRaises(sqlite3.OperationalError):
                connection.execute("DELETE FROM product_inventory")
        finally:
            connection.close()

    def test_read_only_file_system_permissions_are_enough(self):
        db = Database(self)
        os.chmod(db.path, 0o444)
        self.addCleanup(os.chmod, db.path, 0o644)
        self.assertEqual(snapshot(db).coverage.products, 3)


class BridgeTests(unittest.TestCase):

    def candidates(self):
        return [ProductCandidate(A, f"Produit {A}", 2.0, 3.0, 9.0, None, None, 49.0,
                                 "fashion_bags_accessories"),
                ProductCandidate(B, f"Produit {B}", 1.0, 2.0, 8.0, None, None, 49.9,
                                 "fashion_bags_accessories")]

    def test_merge_is_identical_to_the_application_path(self):
        db = Database(self)
        db.execute("UPDATE product_inventory SET stock_quantity = -3 WHERE product_id = ?", B)
        expected = apply_saved_inventory(self.candidates(),
                                         load_inventory([A, B], db.path))
        gc.collect()
        snap = snapshot(db)
        request, problems = request_from_snapshot(
            snap, self.candidates(), simulation_week="2018-06-16",
            historical_prices={A: 49.0, B: 49.9}, generated_at=READ_AT)
        self.assertEqual((list(request.candidates), problems), (expected[0], expected[1]))
        self.assertTrue(problems)  # the invalid row is reported, exactly as in the application
        rows = load_inventory([A, B, C], db.path)
        gc.collect()
        self.assertEqual(saved_rows(snap), rows)

    def test_snapshot_to_report(self):
        snap = snapshot(Database(self))
        request, _ = request_from_snapshot(
            snap, self.candidates(), simulation_week="2018-06-16",
            historical_prices={A: 49.0, B: 49.9}, generated_at=READ_AT)
        self.assertEqual(request.profile, profile())
        report = run_strategy(request).report()
        self.assertEqual(report.presented_product_id, A)
        self.assertEqual(report.brief.product.price.amount, 250.0)
        self.assertEqual(report.brief.product.stock_quantity, 12)

    def test_missing_or_invalid_profile_is_refused(self):
        with self.assertRaises(StrategyInputError):
            request_from_snapshot(snapshot(Database(self, with_profile=False)), self.candidates(),
                                  simulation_week="2018-06-16", historical_prices={})
        db = Database(self)
        db.execute("UPDATE business_profile SET profile_json = ?", "{}")
        with self.assertRaises(StrategyInputError):
            request_from_snapshot(snapshot(db), self.candidates(), simulation_week="2018-06-16",
                                  historical_prices={})


class IndependenceTests(unittest.TestCase):

    def test_adapter_imports_no_ui_llm_simulation_or_writing_storage(self):
        code = ("import sys; import business_data.snapshot, strategy.sources; "
                "bad = [m for m in ('streamlit', 'google', 'test_gemini', 'test_inference', "
                "'strategy.storage', 'lightgbm') if m in sys.modules]; print(bad)")
        output = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True,
                                text=True, check=True).stdout.strip()
        self.assertEqual(output, "[]")


if __name__ == "__main__":
    unittest.main()
