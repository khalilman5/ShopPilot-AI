"""Defect 6: catalogue values are validated before any write, with readable messages.

Temporary databases only.
"""

import gc
import hashlib
import shutil
import tempfile
import unittest
from pathlib import Path

from strategy.inventory import engagement_rate, parse_inventory_rows
from strategy.storage import init_db, load_inventory, save_inventory


def row(**values):
    base = {"product_id": "A", "name": "Sac rose", "stock_quantity": 3, "price": 120.0,
            "category": "bags", "instagram_views": 100, "instagram_likes": 5,
            "instagram_comments": 1, "instagram_shares": 0}
    base.update(values)
    return base


class ParsingTests(unittest.TestCase):

    def test_invalid_values_get_a_french_message(self):
        cases = {
            "negative stock": ({"stock_quantity": -1}, "le stock"),
            "decimal stock": ({"stock_quantity": 2.5}, "le stock"),
            "text views": ({"instagram_views": "beaucoup"}, "le nombre de vues"),
            "infinite views": ({"instagram_views": float("inf")}, "le nombre de vues"),
            "boolean likes": ({"instagram_likes": True}, "le nombre de likes"),
            "negative shares": ({"instagram_shares": -2}, "le nombre de partages"),
            "negative price": ({"price": -5}, "le prix"),
            "infinite price": ({"price": float("inf")}, "le prix"),
            "text price": ({"price": "cher"}, "le prix"),
            "interactions above views": ({"instagram_views": 10, "instagram_likes": 20},
                                         "dépasse le nombre de vues"),
        }
        for name, (values, expected) in cases.items():
            with self.subTest(case=name):
                with self.assertRaises(ValueError) as caught:
                    parse_inventory_rows([row(**values)])
                self.assertIn("Sac rose", str(caught.exception))
                self.assertIn(expected, str(caught.exception))
                self.assertNotIn("could not convert", str(caught.exception))

    def test_missing_values_stay_unknown(self):
        record, = parse_inventory_rows([row(stock_quantity=None, price=float("nan"),
                                            instagram_likes=None)])
        self.assertIsNone(record.stock_quantity)
        self.assertIsNone(record.price)
        self.assertIsNone(record.engagement_score)  # incomplete metrics: unavailable

    def test_zero_views_keep_engagement_unavailable(self):
        record, = parse_inventory_rows([row(instagram_views=0, instagram_likes=0,
                                            instagram_comments=0, instagram_shares=0)])
        self.assertIsNone(record.engagement_score)
        self.assertIsNone(engagement_rate(0, 4, 0, 0))

    def test_legitimate_extreme_values(self):
        record, = parse_inventory_rows([row(stock_quantity=0, instagram_views=10**9,
                                            instagram_likes=10**9, instagram_comments=0,
                                            instagram_shares=0, price=0.0)])
        self.assertEqual(record.stock_quantity, 0)  # known zero, not unknown
        self.assertEqual(record.engagement_score, 100.0)  # interactions == views
        self.assertEqual(record.price, 0.0)
        record, = parse_inventory_rows([row(stock_quantity="12")])
        self.assertEqual(record.stock_quantity, 12)


class PersistenceTests(unittest.TestCase):

    def setUp(self):
        folder = Path(tempfile.mkdtemp())

        def cleanup():
            gc.collect()
            shutil.rmtree(folder, ignore_errors=True)

        self.addCleanup(cleanup)
        self.db = folder / "shop.db"
        init_db(self.db)
        save_inventory([row()], self.db)
        gc.collect()

    def digest(self):
        gc.collect()
        return hashlib.sha256(self.db.read_bytes()).hexdigest()

    def test_rejected_rows_leave_the_database_unchanged(self):
        before = self.digest()
        for values in ({"stock_quantity": -4}, {"instagram_views": "x"},
                       {"instagram_views": float("inf")}, {"price": -1}):
            with self.subTest(values=values), self.assertRaises(ValueError):
                save_inventory([row(**values)], self.db)
            self.assertEqual(self.digest(), before)
        self.assertEqual(load_inventory(["A"], self.db)["A"]["stock_quantity"], 3)

    def test_no_partial_write_when_one_row_of_a_batch_is_invalid(self):
        before = self.digest()
        with self.assertRaises(ValueError):
            save_inventory([row(product_id="B", name="Sac noir", stock_quantity=7),
                            row(product_id="C", name="Sac vert", stock_quantity=-1)], self.db)
        self.assertEqual(self.digest(), before)
        self.assertEqual(load_inventory(["B", "C"], self.db), {})

    def test_valid_rows_are_saved(self):
        save_inventory([row(stock_quantity=0)], self.db)
        self.assertEqual(load_inventory(["A"], self.db)["A"]["stock_quantity"], 0)


if __name__ == "__main__":
    unittest.main()
