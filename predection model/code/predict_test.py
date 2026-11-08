"""Generate predictions for the held-out test dataset."""
from pathlib import Path
import sys

import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent
CODE_DIR = BASE_DIR / "code"
sys.path.insert(0, str(CODE_DIR))
from lightgbm_model import SalesLightGBM

TEST_PATH = BASE_DIR / "data" / "test.csv"
MODEL_PATH = CODE_DIR / "lightgbm_l1_sales_model.joblib"
OUTPUT_PATH = BASE_DIR / "data" / "test_predictions.csv"


def main():
    for path in (TEST_PATH, MODEL_PATH):
        if not path.exists():
            raise FileNotFoundError(f"Required file not found: {path}")

    test_df = pd.read_csv(TEST_PATH)
    model = SalesLightGBM.load(MODEL_PATH)
    predictions = model.predict(test_df)

    results = test_df.copy()
    results["predicted_units_sold_next_7_days"] = predictions
    results.to_csv(OUTPUT_PATH, index=False)

    print(f"Predicted {len(results):,} test rows")
    print(f"Predictions saved to: {OUTPUT_PATH}")
    if model.TARGET_COL in test_df.columns:
        metrics = model.evaluate(test_df)
        print("Test metrics:")
        for name, value in metrics.items():
            print(f"  {name.upper()}: {value:.4f}")


if __name__ == "__main__":
    main()

