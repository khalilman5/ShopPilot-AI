"""Business profile tests: validation, storage and scoring independence.

All shops are mock data. Databases are temporary files.
"""

import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from dataclasses import fields, replace
from pathlib import Path

from strategy.models import (
    BUSINESS_TYPES,
    CHANNELS,
    TEXT_LIMITS,
    BusinessProfile,
    ProductCandidate,
    ProfileFieldError,
)
from strategy.profile import (
    BUSINESS_TYPE_LABELS,
    CHANNEL_LABELS,
    missing_profile_information,
    profile_context,
    profile_error_message,
    profile_from_dict,
    profile_to_dict,
)
from strategy.scoring import rank_products
from strategy.storage import (
    init_db,
    load_inventory,
    load_profile,
    save_inventory,
    save_profile,
)

NEW_FIELDS = {
    "city": "Fès",
    "business_type": "electronics",
    "sector": "Téléphonie",
    "description": "Boutique mock",
    "preferred_language": "ary",
    "available_channels": ("instagram", "email"),
    "target_customers": "Étudiants",
    "target_customers_basis": "customer_data",
    "has_physical_store": True,
    "has_customer_contacts": False,
}


class ProfileValidationTests(unittest.TestCase):

    def assert_rejected(self, field, **values):
        with self.assertRaises(ProfileFieldError) as caught:
            BusinessProfile(**{"business_name": "Mock", **values})
        self.assertEqual(caught.exception.field, field)
        self.assertIsInstance(caught.exception, ValueError)

    def test_old_calls_still_work(self):
        by_name = BusinessProfile("Mock")
        by_position = BusinessProfile("Mock", "Morocco", ("clear_stock",), 100.0, 60)

        self.assertEqual((by_name.budget_mad, by_name.available_minutes), (0.0, 120))
        self.assertEqual((by_position.budget_mad, by_position.available_minutes), (100.0, 60))

    def test_new_fields_are_optional_and_unknown_by_default(self):
        profile = BusinessProfile("Mock")

        for name in ("city", "business_type", "sector", "description",
                     "available_channels", "target_customers"):
            self.assertIsNone(getattr(profile, name), name)
        self.assertEqual(profile.target_customers_basis, "assumption")

    def test_all_documented_values_are_accepted(self):
        for business_type in BUSINESS_TYPES:
            BusinessProfile("Mock", business_type=business_type)
        BusinessProfile("Mock", available_channels=CHANNELS, preferred_language="ary")

    def test_text_is_trimmed_and_blank_means_not_provided(self):
        profile = BusinessProfile("  Mock ", city="  Fès ", sector="   ")

        self.assertEqual((profile.business_name, profile.city), ("Mock", "Fès"))
        self.assertIsNone(profile.sector)

    def test_text_rules(self):
        for name, limit in TEXT_LIMITS.items():
            with self.subTest(name):
                BusinessProfile(**{"business_name": "Mock", name: "x" * limit})
                self.assert_rejected(name, **{name: "x" * (limit + 1)})
                self.assert_rejected(name, **{name: 5})
        for blank in ("", "  ", None):
            self.assert_rejected("business_name", business_name=blank)

    def test_budget_rules(self):
        for value in (0, 0.0, 250, 1234.5):
            self.assertEqual(BusinessProfile("Mock", budget_mad=value).budget_mad, value)
        for value in (-1, float("nan"), float("inf"), True, "100", None):
            with self.subTest(value):
                self.assert_rejected("budget_mad", budget_mad=value)

    def test_time_rules(self):
        self.assertEqual(BusinessProfile("Mock", available_minutes=0).available_minutes, 0)
        for value in (-1, 12.5, float("nan"), True, "60", None):
            with self.subTest(value):
                self.assert_rejected("available_minutes", available_minutes=value)

    def test_choice_rules(self):
        self.assert_rejected("objectives", objectives=())
        self.assert_rejected("objectives", objectives=("clear_stock", "clear_stock"))
        self.assert_rejected("objectives", objectives=("unknown",), objective_weights={"unknown": 1})
        self.assert_rejected("objectives", objectives="clear_stock")
        self.assert_rejected("available_channels", available_channels=("radio",))
        self.assert_rejected("available_channels", available_channels=("email", "email"))
        self.assert_rejected("business_type", business_type="bank")
        self.assert_rejected("preferred_language", preferred_language="en")
        self.assert_rejected("target_customers_basis", target_customers_basis="guess")

    def test_prerequisites_are_yes_no_or_not_provided(self):
        profile = BusinessProfile("Mock")
        self.assertIsNone(profile.has_physical_store)
        self.assertIsNone(profile.has_customer_contacts)

        for value in (True, False, None):
            BusinessProfile("Mock", has_physical_store=value, has_customer_contacts=value)
        for value in (1, 0, "oui", "False"):
            with self.subTest(value):
                self.assert_rejected("has_physical_store", has_physical_store=value)
                self.assert_rejected("has_customer_contacts", has_customer_contacts=value)

    def test_profile_saved_before_feature_2_still_loads(self):
        saved = {
            "version": 1, "business_name": "ShopPilot Boutique", "market": "Morocco",
            "objectives": ["increase_sales", "clear_stock", "increase_engagement"],
            "budget_mad": 2000.0, "available_minutes": 450,
            "objective_weights": {"increase_sales": 5, "clear_stock": 5,
                                  "increase_engagement": 5},
            "city": "rabat", "business_type": "fashion", "sector": "sac a main",
            "description": "Boutique mock", "preferred_language": "fr",
            "available_channels": ["instagram"], "target_customers": None,
            "target_customers_basis": "assumption",
        }
        profile = profile_from_dict(saved)

        self.assertEqual((profile.city, profile.budget_mad), ("rabat", 2000.0))
        self.assertIsNone(profile.has_physical_store)
        self.assertIsNone(profile.has_customer_contacts)

    def test_weight_rules(self):
        for weights in ({}, {"clear_stock": -1}, {"clear_stock": float("nan")},
                        {"clear_stock": 0}, {"clear_stock": "5"}, None):
            with self.subTest(weights):
                self.assert_rejected(
                    "objective_weights", objectives=("clear_stock",), objective_weights=weights)


class ProfileHelperTests(unittest.TestCase):

    def test_every_choice_has_a_french_label(self):
        self.assertEqual(set(BUSINESS_TYPE_LABELS), set(BUSINESS_TYPES))
        self.assertEqual(set(CHANNEL_LABELS), set(CHANNELS))

    def test_every_field_error_has_a_french_message(self):
        for field in fields(BusinessProfile):
            if field.name == "market":
                continue
            message = profile_error_message(ProfileFieldError(field.name, "x"))
            self.assertNotIn("valeur non valide", message, field.name)
            self.assertNotIn("{", message)

    def test_missing_information_is_listed(self):
        self.assertEqual(len(missing_profile_information(BusinessProfile("Mock"))), 6)
        self.assertEqual(missing_profile_information(BusinessProfile("Mock", **NEW_FIELDS)), ())
        self.assertNotIn(
            "canaux utilisés",
            missing_profile_information(BusinessProfile("Mock", available_channels=())))

    def test_context_never_fills_gaps(self):
        self.assertEqual(profile_context(BusinessProfile("Mock")), {})

    def test_context_labels_target_customers(self):
        guess = BusinessProfile("Mock", target_customers="Étudiants")
        real = replace(guess, target_customers_basis="customer_data")

        self.assertIn("hypothèse", profile_context(guess)["clientele_visee"]["fiabilite"])
        self.assertIn("données clients", profile_context(real)["clientele_visee"]["fiabilite"])

    def test_context_reports_prerequisites_only_when_provided(self):
        self.assertNotIn("magasin_physique", profile_context(BusinessProfile("Mock")))
        context = profile_context(BusinessProfile(
            "Mock", has_physical_store=False, has_customer_contacts=True))
        self.assertEqual(context["magasin_physique"], "Non")
        self.assertEqual(context["liste_contacts_clients"], "Oui")

    def test_context_never_contains_the_budget(self):
        profile = BusinessProfile("Mock", budget_mad=98765, **NEW_FIELDS)
        self.assertNotIn("98765", json.dumps(profile_context(profile)))

    def test_round_trip_through_json(self):
        for profile in (
            BusinessProfile("Mock"),
            BusinessProfile("Mock", available_channels=()),
            BusinessProfile("متجر", budget_mad=1500.5, available_minutes=90, **NEW_FIELDS),
        ):
            data = json.loads(json.dumps(profile_to_dict(profile)))
            self.assertEqual(profile_from_dict(data), profile)

    def test_loading_is_tolerant_to_missing_and_extra_keys_only(self):
        self.assertEqual(
            profile_from_dict({"version": 1, "business_name": "Mock", "later": 1}),
            BusinessProfile("Mock"))
        for bad in (None, [], {}, {"version": 2, "business_name": "Mock"}, {"version": 1},
                    {"version": 1, "business_name": "Mock", "budget_mad": -5}):
            with self.subTest(bad), self.assertRaises(ValueError):
                profile_from_dict(bad)


class ProfileStorageTests(unittest.TestCase):

    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.db = Path(folder.name) / "mock.db"

    def dump(self):
        with closing(sqlite3.connect(self.db)) as connection:
            tables = {r[0]: r[1] for r in connection.execute(
                "SELECT name, sql FROM sqlite_master WHERE type = 'table'")}
            rows = connection.execute("SELECT * FROM product_inventory").fetchall()
        return tables, rows

    def test_loading_creates_nothing(self):
        self.assertIsNone(load_profile(self.db))
        self.assertFalse(self.db.exists())

        init_db(self.db)
        content = self.db.read_bytes()
        self.assertIsNone(load_profile(self.db))
        self.assertEqual(self.db.read_bytes(), content)

    def test_saving_is_additive_and_keeps_the_inventory(self):
        init_db(self.db)
        save_inventory([{
            "product_id": "A", "name": "Mock", "stock_quantity": 3, "price": 10.0,
            "category": "mock", "instagram_views": 5, "instagram_likes": 1,
            "instagram_comments": 0, "instagram_shares": 0,
        }], self.db)
        tables, rows = self.dump()

        save_profile(profile_to_dict(BusinessProfile("Mock")), self.db)
        new_tables, new_rows = self.dump()

        self.assertEqual(new_rows, rows)
        self.assertEqual(new_tables["product_inventory"], tables["product_inventory"])
        self.assertEqual(set(new_tables) - set(tables), {"business_profile"})
        self.assertEqual(load_inventory(["A"], self.db)["A"]["stock_quantity"], 3)

    def test_save_replaces_only_the_same_profile(self):
        for name in ("Un", "Deux"):
            save_profile(profile_to_dict(BusinessProfile(name)), self.db)
        save_profile(profile_to_dict(BusinessProfile("Autre")), self.db, "shop-2")

        self.assertEqual(profile_from_dict(load_profile(self.db)).business_name, "Deux")
        self.assertEqual(load_profile(self.db, "shop-2")["business_name"], "Autre")
        self.assertIsNone(load_profile(self.db, "shop-3"))

    def test_damaged_json_raises_value_error(self):
        save_profile({}, self.db)
        with closing(sqlite3.connect(self.db)) as connection, connection:
            connection.execute("UPDATE business_profile SET profile_json = '{bad'")
        with self.assertRaises(ValueError):
            load_profile(self.db)


class ScoringIndependenceTests(unittest.TestCase):
    """The profile fields added in Feature 1 must not change product scores."""

    ITEMS = [
        ProductCandidate("A", "A", 12, 6, 20, 10, 8.0),
        ProductCandidate("B", "B", 4, 3, 18, 40, 2.0),
        ProductCandidate("C", "C", 7.5, 5, 12, None, None),
        ProductCandidate("D", "D", 30, 9, 25, 0, 15.0),
        ProductCandidate("E", "E", None, 2, 9, 22, None),
    ]
    ALL = ("increase_sales", "clear_stock", "increase_engagement")

    # Calculated with commit aa5ac31, before the profile was extended.
    FROZEN = [
        (ALL, None,
         [("A", 52.51), ("C", 51.0), ("E", 46.67), ("B", 41.89), ("D", 60.89)]),
        (("increase_sales",), None,
         [("A", 90.59), ("C", 53.0), ("E", 50.0), ("B", 8.71), ("D", 93.04)]),
        (("clear_stock", "increase_engagement"), None,
         [("B", 58.48), ("C", 50.0), ("E", 45.0), ("A", 33.48), ("D", 44.81)]),
        (ALL, {"increase_sales": 7, "clear_stock": 2, "increase_engagement": 1},
         [("A", 70.11), ("C", 52.1), ("E", 48.0), ("B", 27.8), ("D", 74.09)]),
    ]

    def test_scores_match_the_values_before_feature_1(self):
        for objectives, weights, expected in self.FROZEN:
            options = {} if weights is None else {"objective_weights": weights}
            for extra in ({}, NEW_FIELDS):
                with self.subTest(objectives=objectives, extra=bool(extra)):
                    result = rank_products(self.ITEMS, BusinessProfile(
                        "Mock", objectives=objectives, **options, **extra))
                    self.assertEqual(
                        [(p.product_id, p.total_score) for p in result.ranked_products],
                        expected)

    def test_each_new_field_leaves_the_whole_result_identical(self):
        base = BusinessProfile("Mock")
        reference = rank_products(self.ITEMS, base)

        for name, value in NEW_FIELDS.items():
            with self.subTest(name):
                self.assertEqual(
                    rank_products(self.ITEMS, replace(base, **{name: value})), reference)

    def test_budget_and_time_do_not_change_scores(self):
        reference = rank_products(self.ITEMS, BusinessProfile("Mock")).ranked_products
        for budget, minutes in ((0, 0), (50, 30), (100000, 5000)):
            self.assertEqual(
                rank_products(self.ITEMS, BusinessProfile(
                    "Mock", budget_mad=budget, available_minutes=minutes)).ranked_products,
                reference)


if __name__ == "__main__":
    unittest.main()
