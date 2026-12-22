import json
import unittest

import lightgbm as lgb
import numpy as np
import pandas as pd

from explain import describe, explain
from merchant import forecast, prepare
from portable import DEST


class ExplanationTests(unittest.TestCase):
    def setUp(self):
        self.t = pd.Timestamp("2026-01-05")
        self.history = pd.DataFrame({
            "store_id": "A", "item_id": "a", "units": np.arange(84) % 5,
            "date": pd.date_range(end=self.t - pd.Timedelta(days=1), periods=84)})
        self.model = lgb.Booster(model_file=str(DEST / "model_1.txt"))

    def test_predictions_and_full_attributions(self):
        history = pd.concat([self.history, self.history.assign(item_id="b", units=0)])
        plain = forecast(history, self.t)
        detailed = forecast(history, self.t, explain_predictions=True)
        pd.testing.assert_frame_equal(plain, detailed[plain.columns])
        for row in detailed.itertuples():
            parts = json.loads(row.contributions_json)
            self.assertEqual({p["feature"] for p in parts}, set(self.model.feature_name()))
            self.assertEqual(len(parts), len(self.model.feature_name()))
            factors = [p["multiplier"] for p in parts]
            self.assertAlmostEqual(row.reference_units * np.prod(factors), row.expected_units)
            self.assertIn(f"{row.expected_units:.2f}", row.explanation)
            self.assertIsNone(next(p["value"] for p in parts if p["feature"] == "price_change"))
            magnitudes = [abs(p["log_contribution"]) for p in parts]
            self.assertEqual(magnitudes, sorted(magnitudes, reverse=True))

    def test_wrong_prediction_rejected(self):
        _, x = prepare(self.history, self.t)
        with self.assertRaisesRegex(ValueError, "reproduce"):
            explain(self.model, x, [123456])

    def test_descriptions(self):
        for name in self.model.feature_name():
            self.assertTrue(describe(name, 1.0))
        self.assertIn("1 unit)", describe("lag_1", 1.0))
        self.assertIn("84 days", describe("days_since_sale", 85))
        self.assertIn("Missing", describe("relative_price", np.nan))

