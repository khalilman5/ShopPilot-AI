"""Train and evaluate an L1-loss LightGBM sales model."""
from pathlib import Path
import sys

import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent
CODE_DIR = BASE_DIR / "code"
sys.path.insert(0, str(CODE_DIR))
from lightgbm_model import SalesLightGBM

TRAIN_PATH = BASE_DIR / "data" / "train.csv"
TEST_PATH = BASE_DIR / "data" / "test.csv"
MODEL_PATH = CODE_DIR / "lightgbm_l1_sales_model.joblib"
PREDICTIONS_PATH = BASE_DIR / "data" / "test_predictions.csv"


def main():
    train_df = pd.read_csv(TRAIN_PATH)
    test_df = pd.read_csv(TEST_PATH)

    model = SalesLightGBM(
        objective="regression_l1",
        n_estimators=500,
        learning_rate=0.03,
        num_leaves=31,
        subsample=0.8,
        colsample_bytree=0.8,
        random_state=42,
    )
    model.fit(train_df)

    results = test_df.copy()
    results["predicted_units_sold_next_7_days"] = model.predict(test_df)
    results.to_csv(PREDICTIONS_PATH, index=False)
    model.save(MODEL_PATH)

    metrics = model.evaluate(test_df)
    print(f"Predictions saved to: {PREDICTIONS_PATH}")
    print(f"Model saved to: {MODEL_PATH}")
    print("Test metrics:")
    for name, value in metrics.items():
        print(f"  {name.upper()}: {value:.4f}")


if __name__ == "__main__":
    main()

