"""J2: evidence registry built only from available inputs."""

import json
import unittest

from pydantic import ValidationError

from strategy.context import (
    RELIABILITY,
    Evidence,
    StrategyContext,
    build_context,
    confirmed_price_mad,
)
from strategy.models import BusinessProfile, ProductCandidate
from test_gemini import prix_confirme_mad

A, B = "a" * 32, "b" * 32


def profile(**values):
    base = dict(
        business_name="Boutique Démo", objectives=("increase_sales", "increase_engagement"),
        objective_weights={"increase_sales": 3, "increase_engagement": 1}, budget_mad=2000.0,
        available_minutes=450, city="Rabat", business_type="fashion", sector="sacs à main",
        description="Boutique de sacs.", available_channels=("instagram",),
        target_customers="Jeunes femmes actives", target_customers_basis="assumption",
        has_physical_store=False, has_customer_contacts=None,
    )
    base.update(values)
    return BusinessProfile(**base)


def products(stock_a=12, price_a=250.0, engagement_a=10.3, name_a="Sac rose", projection_a=1.3):
    return [
        ProductCandidate(A, name_a, projection_a, 1.0, 7.0, stock_a, engagement_a, price_a),
        ProductCandidate(B, f"Produit {B}", 0.4, 2.0, 4.0, None, None, 49.9),
    ]


def context(prof=None, items=None, prices=None):
    return build_context(prof or profile(), items or products(), simulation_week="2018-06-16",
                         historical_prices={A: 49.0, B: 49.9} if prices is None else prices)


class EvidenceTests(unittest.TestCase):

    def test_identifiers_are_stable_unique_and_traceable(self):
        ctx = context()
        ids = [e.id for e in ctx.evidence] + [m.id for m in ctx.missing]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(ctx.get("business.city").value, "Rabat")
        self.assertEqual(ctx.get(f"product.{A}.stock").value, 12)
        self.assertEqual([e.id for e in ctx.evidence], [e.id for e in context().evidence])
        for item in ctx.evidence:
            with self.subTest(evidence=item.id):
                self.assertEqual(item.reliability, RELIABILITY[item.kind])
                self.assertTrue(item.source)

    def test_every_field_is_either_evidence_or_missing(self):
        ctx = context()
        for field in ("name", "stock", "price", "engagement", "projection"):
            for pid in (A, B):
                with self.subTest(product=pid[:1], field=field):
                    found = ctx.has(f"product.{pid}.{field}") + any(
                        m.id == f"missing.product.{pid}.{field}" for m in ctx.missing)
                    self.assertEqual(found, 1)

    def test_olist_data_is_simulated_and_never_content(self):
        ctx = context()
        simulated = ctx.of_kind("simulated")
        self.assertEqual({e.field for e in simulated},
                         {"units_previous_7d", "units_previous_30d", "projection"})
        for item in simulated:
            self.assertEqual(item.source, "olist_simulation.predict_week")
            self.assertEqual(item.content_use, "not_allowed")
            self.assertIn("simul", item.statement.lower())
            self.assertIn("olist", item.statement.lower())

    def test_target_audience_keeps_its_basis(self):
        self.assertEqual(context().get("business.target_customers").kind, "assumption")
        declared = context(profile(target_customers_basis="customer_data"))
        self.assertEqual(declared.get("business.target_customers").kind, "declared")

    def test_engagement_is_calculated_not_declared(self):
        item = context().get(f"product.{A}.engagement")
        self.assertEqual((item.kind, item.content_use), ("calculated", "not_allowed"))

    def test_budget_is_never_content(self):
        self.assertEqual(context().get("business.budget_mad").content_use, "not_allowed")


class MissingDataTests(unittest.TestCase):

    def test_unknown_stock_is_missing_not_zero(self):
        ctx = context()
        self.assertFalse(ctx.has(f"product.{B}.stock"))
        self.assertTrue(any(m.id == f"missing.product.{B}.stock" for m in ctx.missing))

    def test_zero_stock_is_a_declared_stock_out(self):
        item = context(items=products(stock_a=0)).get(f"product.{A}.stock")
        self.assertEqual((item.value, item.kind, item.content_use), (0, "declared", "not_allowed"))

    def test_technical_name_is_not_a_commercial_name(self):
        ctx = context()
        self.assertFalse(ctx.has(f"product.{B}.name"))
        self.assertIn(f"missing.product.{B}.name", [m.id for m in ctx.missing])

    def test_missing_profile_information_is_listed(self):
        prof = profile(city=None, business_type=None, sector=None, description=None,
                       target_customers=None, available_channels=None, has_physical_store=None)
        missing = {m.id for m in context(prof).missing}
        for field in ("city", "business_type", "sector", "description", "target_customers",
                      "channels_used", "has_physical_store", "has_customer_contacts"):
            self.assertIn(f"missing.business.{field}", missing)

    def test_missing_projection_is_not_zero(self):
        ctx = context(items=products(projection_a=None))
        self.assertFalse(ctx.has(f"product.{A}.projection"))
        self.assertIn(f"missing.product.{A}.projection", [m.id for m in ctx.missing])

    def test_no_channel_used_differs_from_unknown(self):
        self.assertEqual(context(profile(available_channels=())).get("business.channels_used").value, ())


class PriceTests(unittest.TestCase):

    def test_price_rule_matches_the_application(self):
        for price, history, in_mapping in ((250.0, 49.0, True), (49.0, 49.0, True), (0.0, 49.0, True),
                                           (None, 49.0, True), (250.0, None, True),
                                           (250.0, None, False)):
            with self.subTest(price=price, history=history, in_mapping=in_mapping):
                mapping = {A: history} if in_mapping else {}
                expected = prix_confirme_mad(price, mapping.get(A, price))
                items = [ProductCandidate(A, "Sac rose", 1.0, price=price)]
                ctx = build_context(profile(), items, simulation_week="2018-06-16",
                                    historical_prices=mapping)
                found = ctx.get(f"product.{A}.price").value if ctx.has(f"product.{A}.price") else None
                self.assertEqual(found, expected)
                self.assertEqual(confirmed_price_mad(price, mapping.get(A, price)), expected)

    def test_olist_price_is_never_labelled_mad(self):
        ctx = context()
        self.assertFalse(ctx.has(f"product.{B}.price"))  # 49.9 is the Olist price (reais)
        self.assertIn("MAD", ctx.get(f"product.{A}.price").statement)

    def test_unknown_history_means_unconfirmed(self):
        self.assertFalse(context(prices={}).has(f"product.{A}.price"))


class ValidationTests(unittest.TestCase):

    def test_duplicate_products_are_refused(self):
        with self.assertRaises(ValueError):
            build_context(profile(), products() + products()[:1], simulation_week="2018-06-16",
                          historical_prices={})

    def test_bad_week_and_unknown_fields_are_refused(self):
        with self.assertRaises(ValidationError):
            build_context(profile(), products(), simulation_week="16/06/2018", historical_prices={})
        data = json.loads(context().model_dump_json())
        data["evidence"][0]["confidence"] = 0.9
        with self.assertRaises(ValidationError):
            StrategyContext.model_validate_json(json.dumps(data))

    def test_duplicate_identifiers_are_refused(self):
        data = json.loads(context().model_dump_json())
        data["evidence"].append(data["evidence"][0])
        with self.assertRaises(ValidationError):
            StrategyContext.model_validate_json(json.dumps(data))

    def test_unknown_kind_is_refused(self):
        with self.assertRaises(ValidationError):
            Evidence(id="x", subject="business", field="x", statement="x", source="x",
                     kind="verified", reliability="x", content_use="allowed")

    def test_json_round_trip(self):
        ctx = context()
        self.assertEqual(StrategyContext.model_validate_json(ctx.model_dump_json()), ctx)


if __name__ == "__main__":
    unittest.main()
