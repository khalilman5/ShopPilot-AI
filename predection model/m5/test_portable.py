import json
import unittest

import lightgbm as lgb
import numpy as np
import pandas as pd

from merchant import forecast, prepare
from portable import DEST, KEY, splits, window


class PortableTests(unittest.TestCase):
    def setUp(self):
        self.start = pd.Timestamp("2026-01-05")
        self.history = pd.DataFrame(dict(
            store_id="A", item_id="001", units=np.arange(84) % 6,
            date=pd.date_range(end=self.start - pd.Timedelta(days=1), periods=84),
            price=np.repeat(np.arange(1., 13.), 7)))

    def test_identifiers_and_currency(self):
        a = forecast(self.history, self.start)
        changed = self.history.assign(store_id="B", item_id="002", region_id="جهة",
                                      price=self.history.price * 10)
        b = forecast(changed, self.start)
        self.assertEqual(b.region_id.iloc[0], "جهة")
        np.testing.assert_allclose(a.expected_units, b.expected_units)
        self.assertTrue(np.isfinite(forecast(self.history.drop(columns="price"),
                                             self.start).expected_units).all())

    def test_time_boundary(self):
        future = self.history.iloc[:1].assign(date=self.start, units=99999, price=99999)
        altered = pd.concat([self.history, future]).sample(frac=1, random_state=3)
        _, a = prepare(self.history, self.start)
        _, b = prepare(altered, self.start)
        pd.testing.assert_frame_equal(a, b)
        self.assertEqual(a.lag_1.iloc[0], self.history.units.tail(7).sum())

    def test_reject_gaps_duplicates_and_conflicting_regions(self):
        for bad in [self.history.iloc[1:], pd.concat([self.history, self.history]),
                    self.history.assign(region_id=["a", "b"] * 42)]:
            with self.assertRaises(ValueError):
                prepare(bad, self.start)

    def test_split_isolation(self):
        meta = pd.DataFrame({"store_id": np.repeat(list("abcdefghij"), 2)})
        y = np.ones((20, 100))
        prices = pd.DataFrame(np.ones((20, 9)), columns=list(range(32, 89, 7)))
        for train, test in splits(meta):
            a = window(y, prices, 84, train)
            changed_y, changed_p = y.copy(), prices.copy()
            changed_y[test, :] = 500
            changed_y[:, 84:] = 100
            changed_p.iloc[test] = 700
            changed_p.iloc[:, -1] = 300
            pd.testing.assert_frame_equal(a, window(changed_y, changed_p, 84, train))

    def test_saved_folds_and_metrics(self):
        report = pd.read_csv(DEST / "predictions.csv")
        runs = json.loads((DEST / "splits.json").read_text(encoding="utf-8"))
        self.assertEqual(len(runs), 5)
        self.assertEqual(len(report), 121960)
        self.assertFalse(report.duplicated(KEY + ["week_start"]).any())
        self.assertTrue(report.groupby("store_id").fold.nunique().eq(1).all())
        self.assertTrue(report.portable.ge(0).all() and np.isfinite(report.portable).all())
        for run in runs:
            self.assertEqual(len(run["train"]), 8)
            self.assertEqual(len(run["test"]), 2)
            self.assertTrue(set(run["train"]).isdisjoint(run["test"]))
            subset = report[report.fold == run["fold"]]
            self.assertEqual(set(subset.store_id), set(run["test"]))
            self.assertEqual(len(subset), 2 * 3049 * 4)
            model = lgb.Booster(model_file=str(DEST / run["model"]))
            self.assertEqual(model.feature_name(), run["features"])
            self.assertFalse(set(run["features"]) & {"item_id", "state_id", "region_id",
                             "store_id", "dept_id", "price", "snap_days", "events"})
        scores = pd.read_csv(DEST / "metrics.csv")
        row = scores[(scores.group == "all") & (scores.method == "portable")].iloc[0]
        self.assertAlmostEqual(row.wape, (report.portable-report.actual).abs().sum()
                               / report.actual.sum())


if __name__ == "__main__":
    unittest.main()

