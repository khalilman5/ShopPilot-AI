"""Forecast contract tests. All forecasts here are mock values."""

import unittest

import pandas as pd

from strategy.forecasting import (
    DemandForecast,
    MockForecastProvider,
    NoForecastProvider,
    OlistLightGBMProvider,
    apply_forecasts,
)
from strategy.models import BusinessProfile, ProductCandidate
from strategy.scoring import rank_products

DATE = "2018-06-16"


class ForecastContractTests(unittest.TestCase):

    def setUp(self):
        self.items = [
            ProductCandidate("A", "Mock A", None, stock_quantity=5),
            ProductCandidate("B", "Mock B", None, stock_quantity=9),
        ]

    def test_ranking_works_without_any_forecast(self):
        forecasts = NoForecastProvider().forecast(["A", "B"], DATE)
        result = rank_products(
            apply_forecasts(self.items, forecasts), BusinessProfile("Mock"))

        self.assertIsNone(forecasts["A"].units)
        self.assertEqual(forecasts["A"].data_type, "unavailable")
        self.assertIn("increase_sales", result.unavailable_objectives)
        self.assertEqual(result.recommended_product.product_id, "B")
        self.assertIsNone(result.ranked_products[0].demand_score)

    def test_mock_values_are_labelled_and_missing_ones_stay_unavailable(self):
        forecasts = MockForecastProvider({"A": 4}).forecast(["A", "B"], DATE)

        self.assertEqual(forecasts["A"].data_type, "mock")
        self.assertEqual(forecasts["B"].data_type, "unavailable")
        self.assertEqual(
            apply_forecasts(self.items, forecasts)[0].predicted_units_7d, 4)

    def test_olist_provider_wraps_current_model_output(self):
        calls = []

        def fake_predict_week(date):
            calls.append(date)
            return pd.DataFrame(
                {"predicted_units_sold_next_7_days": [1.5]}, index=["A"])

        forecasts = OlistLightGBMProvider(fake_predict_week).forecast(["A", "B"], DATE)

        self.assertEqual(calls, [DATE])
        self.assertEqual(forecasts["A"].units, 1.5)
        self.assertEqual(forecasts["A"].data_type, "predicted")
        self.assertIsNone(forecasts["B"].units)

    def test_olist_provider_rejects_other_horizons_and_bad_output(self):
        with self.assertRaises(ValueError):
            OlistLightGBMProvider(lambda d: None).forecast(["A"], DATE, 30)
        with self.assertRaises(ValueError):
            OlistLightGBMProvider(lambda d: pd.DataFrame()).forecast(["A"], DATE)

    def test_contract_rejects_inconsistent_values(self):
        with self.assertRaises(ValueError):
            DemandForecast("A", None, 7, DATE, "x", "predicted")
        with self.assertRaises(ValueError):
            DemandForecast("A", 3, 7, DATE, "x", "unavailable")
        with self.assertRaises(ValueError):
            DemandForecast("A", -1, 7, DATE, "x", "mock")
        with self.assertRaises(ValueError):
            DemandForecast("A", float("nan"), 7, DATE, "x", "mock")

    def test_non_weekly_forecast_is_not_applied_as_weekly(self):
        forecast = DemandForecast("A", 30, 30, DATE, "x", "mock")
        with self.assertRaises(ValueError):
            apply_forecasts(self.items, {"A": forecast})


if __name__ == "__main__":
    unittest.main()
