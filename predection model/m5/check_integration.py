"""Verify saved predictions, explanations and the API with no writes or training."""
import argparse
import json
from math import isclose, prod

import pandas as pd

from app import app
from merchant import DEST, KEY, forecast


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--llm", action="store_true", help="Also call the local Ollama API")
    args = parser.parse_args()
    start = "2016-05-23"
    source = DEST / "example_m5_history.csv"
    history = pd.read_csv(source, dtype={k: str for k in KEY})
    saved = pd.read_csv(DEST / "example_m5_forecast.csv")
    keys = KEY + ["week_start"]
    result = forecast(history, pd.Timestamp(start), explain_predictions=True)
    require(len(result) == len(saved) == 12, "Expected 12 store items")
    pd.testing.assert_frame_equal(result[saved.columns].sort_values(keys).reset_index(drop=True),
                                  saved.sort_values(keys).reset_index(drop=True),
                                  rtol=1e-7, atol=1e-8, check_dtype=False)
    for row in result.itertuples():
        effects = json.loads(row.contributions_json)
        total = row.reference_units * prod(f["multiplier"] for f in effects)
        require(len(effects) == 17 and isclose(total, row.expected_units, rel_tol=1e-7),
                "SHAP contributions did not recover the prediction")
    print("PASS  12 saved forecasts and 17 SHAP contributions per forecast")

    client = app.test_client()
    def post(path, payload):
        response = client.post("/api/" + path, json=payload)
        require(response.status_code == 200, f"{path} failed ({response.status_code})")
        return response.get_json()

    predictions = post("upload", dict(csv=source.read_text(encoding="utf-8-sig"), start=start))
    api_rows = pd.DataFrame(predictions)[saved.columns].sort_values(keys).reset_index(drop=True)
    pd.testing.assert_frame_equal(api_rows, saved.sort_values(keys).reset_index(drop=True),
                                  rtol=1e-7, atol=1e-8, check_dtype=False)
    sample = next(r for r in predictions if r["item_id"] == "HOBBIES_1_004")
    plan_body = dict(expected=sample["expected_units"], stock=6, incoming=0, safety=3, pack=1)
    plan = post("plan", plan_body)
    require(plan["quantity"] == 10 and plan["packs"] == 10, "Order calculation changed")
    require(post("plan", dict(plan_body, pack=4))["quantity"] == 12, "Pack rounding failed")
    require(post("plan", dict(plan_body, stock=16))["quantity"] == 0, "Overstock check failed")
    print(f"PASS  API forecast {sample['expected_units']:.6f}, order 10, pack rounding and zero order")
    if args.llm:
        recent = [sum(sample["daily"][i:i+7]) for i in range(56, 84, 7)]
        answer = post("recommend", dict(plan_body, language="en", recent=recent))
        require(answer["plan"] == plan, "LLM changed the order calculation")
        require(answer["source"] == "ollama" and answer.get("advice"),
                answer.get("message", "LLM did not return advice"))
        print("PASS  Live Ollama recommendation with unchanged quantities")
    else:
        print("SKIP  Optional local Qwen check. Run with --llm to include it.")


if __name__ == "__main__":
    main()
