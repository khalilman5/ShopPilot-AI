import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from api.main import create_app
from api.settings import Settings


class OlistExplanationTests(unittest.TestCase):
    def test_scenarios_explain_the_saved_models_forecast(self):
        with TestClient(create_app(Settings(db_path=Path("unused.db")))) as client:
            categories = client.get("/api/ml-xai/categories").json()
            self.assertIn("other", categories)
            for days7, days30, days90 in [(0, 0, 0), (3, 10, 25), (15, 40, 120)]:
                row = dict(units_sold_last_7_days=days7, units_sold_last_30_days=days30,
                           units_sold_last_90_days=days90, price=75, freight_value=15,
                           product_category_name="other")
                response = client.post("/api/ml-xai/forecast", json=row)
                self.assertEqual(response.status_code, 200, response.text)
                result = response.json()
                self.assertEqual(set(result["contributions"]), set(row))
                total = result["baseline"] + sum(result["contributions"].values())
                self.assertAlmostEqual(max(total, 0), result["predicted_units"], places=7)
            row["units_sold_last_90_days"] = 0
            self.assertEqual(client.post("/api/ml-xai/forecast", json=row).status_code, 422)
