import unittest
import numpy as np
import pandas as pd

from benchmark import OUT, KEY, features, score


class TestWeeklyForecast(unittest.TestCase):
    def test_historical_boundary(self):
        meta = pd.DataFrame({"store_id": ["CA_1"], "dept_id": ["A"],
                             "item_id": ["sku"], "state_id": ["CA"]})
        cal = pd.DataFrame({"event_name_1": [None] * 371, "event_name_2": None,
                            "snap_CA": 0})
        history = np.arange(364).reshape(1, -1)
        # Day 364 starts the forecast week. Its price may not be observed.
        prices = pd.DataFrame([[2., 4., 999.]], columns=[356, 363, 364])
        x = features(meta, cal, history, prices)
        self.assertEqual(x.price.iloc[0], 4.)
        self.assertEqual(x.lag_1.iloc[0], sum(range(357, 364)))
        self.assertEqual(x.year_ago.iloc[0], sum(range(7)))
        pd.testing.assert_frame_equal(x, features(meta, cal, history, prices.iloc[:, :2]))

    def test_saved_backtest(self):
        df = pd.read_csv(OUT / "weekly_predictions.csv")
        self.assertEqual(len(df), 30490 * 4)
        self.assertFalse(df.duplicated(KEY + ["week_start"]).any())
        self.assertTrue(np.isfinite(df.lightgbm).all() and df.lightgbm.ge(0).all())
        weeks = [group.set_index(KEY).sort_index() for _, group in df.groupby("week_start")]
        self.assertEqual(len(weeks), 4)
        for prior, current in zip(weeks, weeks[1:]):
            np.testing.assert_array_equal(prior.actual, current.last_week)
        recorded = pd.read_csv(OUT / "metrics.csv")
        row = recorded[(recorded.week_start == "all") & (recorded.method == "lightgbm")].iloc[0]
        for k, value in score(df.actual.to_numpy(), df.lightgbm.to_numpy()).items():
            self.assertAlmostEqual(row[k], value)

