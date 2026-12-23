"""Olist simulation data: an explicit cause when the CSV files are missing (regression of the
"La simulation des ventes est indisponible" error after a new clone), and the real catalogue
loading and saving when the data is present.

Temporary databases only; data/shoppilot.db is never opened.
"""

import gc
import re
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from strategy import service, storage
from strategy.business_service import get_business_catalogue, save_business_catalogue

ROOT = Path(__file__).resolve().parents[1]


class OlistDataTests(unittest.TestCase):

    def folder(self):
        path = Path(tempfile.mkdtemp())

        def cleanup():
            gc.collect()
            shutil.rmtree(path, ignore_errors=True)

        self.addCleanup(cleanup)
        return path

    def test_required_files_are_the_ones_the_simulation_reads(self):
        source = (ROOT / "olist_simulation" / "test_inference.py").read_text(encoding="utf-8")
        read = set(re.findall(r'DATA / "([^"]+\.csv)"', source))
        self.assertEqual(read, set(service.REQUIRED_OLIST_FILES))
        self.assertEqual(service.OLIST_DATA_DIR, ROOT / "olist_simulation" / "original data")

    def test_missing_files_are_listed(self):
        folder = self.folder()
        self.assertEqual(service.missing_olist_files(folder), service.REQUIRED_OLIST_FILES)
        for name in service.REQUIRED_OLIST_FILES[:2]:
            (folder / name).write_text("x", encoding="utf-8")
        self.assertEqual(service.missing_olist_files(folder), service.REQUIRED_OLIST_FILES[2:])

    def test_simulation_names_the_missing_files_instead_of_failing_inside_pandas(self):
        empty = self.folder()
        with mock.patch.object(service, "OLIST_DATA_DIR", empty):
            with self.assertRaises(FileNotFoundError) as caught:
                service.olist_simulation("2018-06-16")
        message = str(caught.exception)
        self.assertIn("Données Olist manquantes", message)
        self.assertIn(str(empty), message)
        for name in service.REQUIRED_OLIST_FILES:
            self.assertIn(name, message)

    def test_catalogue_without_data_is_a_503_with_the_cause_in_the_log(self):
        empty, db = self.folder(), self.folder() / "shop.db"
        with mock.patch.object(service, "OLIST_DATA_DIR", empty):
            with self.assertLogs("shoppilot.business.service", "ERROR") as logs:
                response = get_business_catalogue("2018-06-16", db_path=db)
        self.assertEqual((response.status, response.error.code), ("error", "simulation_unavailable"))
        self.assertEqual(response.products, ())  # no invented product
        self.assertIn("olist_orders_dataset.csv", "\n".join(logs.output))
        self.assertFalse(db.exists())


@unittest.skipIf(service.missing_olist_files(service.OLIST_DATA_DIR),
                 "Données Olist absentes de olist_simulation/original data (voir README)")
class RealOlistCatalogueTests(unittest.TestCase):
    """Runs where the Olist CSV files are present (the merchant's computer)."""

    def test_real_catalogue_loads_and_saves(self):
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: (gc.collect(), shutil.rmtree(folder, ignore_errors=True)))
        db = folder / "shop.db"
        loaded = get_business_catalogue("2018-06-16", db_path=db)
        self.assertEqual(loaded.status, "ok", loaded.error)
        self.assertGreater(len(loaded.products), 0)
        self.assertTrue(all(p.category == "fashion_bags_accessories" for p in loaded.products))
        self.assertTrue(all(p.price is None for p in loaded.products))  # never the Olist price
        first = loaded.products[0].product_id
        saved = save_business_catalogue({"rows": [{
            "product_id": first, "name": "Sac test", "stock_quantity": 4, "price": 199.0,
            "instagram_views": 100, "instagram_likes": 5, "instagram_comments": 1, "instagram_shares": 0,
        }]}, db_path=db)
        self.assertEqual(saved.status, "ok", saved.error)
        row = next(p for p in saved.products if p.product_id == first)
        self.assertEqual((row.name, row.stock_quantity, row.price, row.saved), ("Sac test", 4, 199.0, True))
        self.assertEqual(storage.load_inventory([first], db)[first]["stock_quantity"], 4)


if __name__ == "__main__":
    unittest.main()
