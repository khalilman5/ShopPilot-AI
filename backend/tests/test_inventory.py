
import unittest

from strategy.inventory import (
    InventoryRecord,
    apply_inventory,
)
from strategy.models import ProductCandidate


class InventoryTests(unittest.TestCase):

    def test_inventory_updates_product_stock(self):
        candidates = [
            ProductCandidate("A", "Produit A", 10),
        ]

        records = [
            InventoryRecord(
                product_id="A",
                name="Sac noir",
                stock_quantity=15,
                price=250,
            )
        ]

        result = apply_inventory(candidates, records)

        self.assertEqual(result[0].name, "Sac noir")
        self.assertEqual(result[0].stock_quantity, 15)
        self.assertEqual(result[0].price, 250)

    def test_zero_stock_is_preserved(self):
        candidates = [
            ProductCandidate("A", "Produit A", 10),
        ]

        records = [
            InventoryRecord("A", "Sac noir", stock_quantity=0),
        ]

        result = apply_inventory(candidates, records)

        self.assertEqual(result[0].stock_quantity, 0)

    def test_unknown_stock_remains_unknown(self):
        candidates = [
            ProductCandidate("A", "Produit A", 10),
        ]

        result = apply_inventory(candidates, [])

        self.assertIsNone(result[0].stock_quantity)

    def test_unmatched_product_is_preserved(self):
        candidates = [
            ProductCandidate("A", "Produit A", 10),
        ]

        records = [
            InventoryRecord("B", "Sac B", stock_quantity=5),
        ]

        result = apply_inventory(candidates, records)

        self.assertEqual(result[0].product_id, "A")
        self.assertIsNone(result[0].stock_quantity)

    def test_negative_stock_is_rejected(self):
        with self.assertRaises(ValueError):
            InventoryRecord("A", "Sac A", stock_quantity=-5)


if __name__ == "__main__":
    unittest.main()
