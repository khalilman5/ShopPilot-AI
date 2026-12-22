"""Run next to ShopPilot-Demo.zip with py -3.11 run_example.py."""
import io
import csv
import json
import math
import sys
import tempfile
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parent


def example(folder):
    sys.path.insert(0, str(folder))
    from app import app
    client = app.test_client()

    def post(endpoint, body):
        response = client.post("/api/" + endpoint, json=body)
        if response.status_code != 200:
            raise RuntimeError(response.get_data(as_text=True))
        return response.get_json()

    history = (folder / "examples/one_item.csv").read_text(encoding="utf-8-sig")
    row, = post("upload", {"csv": history, "start": "2016-05-23"})
    prediction = row["expected_units"]
    factors = row["drivers"]
    reconstructed = row["reference_units"] * math.prod(d["multiplier"] for d in factors)
    assert len(row["daily"]) == 84 and len(factors) == 17
    assert math.isclose(prediction, reconstructed, rel_tol=1e-8)
    assert math.isclose(prediction, 12.990942386564454, rel_tol=1e-7)
    print(row["item_id"], row["explanation"], flush=True)

    # Read the seven held-out sales only after forecasting.
    raw = ROOT / "ShopPilot AI/predection model/m5/raw/m5.zip"
    actual = None
    if raw.exists():
        with ZipFile(raw) as archive, archive.open("sales_test_evaluation.csv") as file:
            sales = csv.DictReader(io.TextIOWrapper(file, encoding="utf-8-sig"))
            match = next(r for r in sales if r["store_id"] == row["store_id"]
                         and r["item_id"] == row["item_id"])
            actual = [int(match[f"d_{i}"]) for i in range(1942, 1949)]
            print("Actual daily units:", actual, "Total:", sum(actual))

    # Hypothetical stock settings, independent of the observed M5 sales.
    inventory = dict(expected=prediction, stock=6, incoming=0, safety=3, pack=4)
    plan = post("plan", inventory)
    assert plan["quantity"] == 12 and plan["packs"] == 3
    covered = post("plan", dict(inventory, stock=16))
    assert covered["quantity"] == 0
    recent = [sum(row["daily"][i:i+7]) for i in range(56, 84, 7)]
    answer = post("recommend", dict(inventory, language="en", recent=recent))
    assert answer["plan"] == plan
    report = dict(forecast=row, actual_daily_units=actual, inventory_scenario=inventory,
                  recommendation=answer, alternative_with_16_in_stock=covered)
    print(json.dumps(answer, indent=2))
    (ROOT / "example_result.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    if answer["source"] != "ollama" or not answer.get("advice"):
        raise RuntimeError("Planner passed but live Qwen advice was unavailable")
    print("PASS: prediction, SHAP, pack rounding, no-order scenario and live Qwen advice")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        with ZipFile(ROOT / "ShopPilot-Demo.zip") as archive:
            archive.extractall(temp)
        example(Path(temp) / "m5")
