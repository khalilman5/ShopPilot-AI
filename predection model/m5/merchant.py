"""Forecast a week from a merchant's own daily history, with optional region labels."""
import argparse
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd

from explain import explain
from portable import DAYS, DEST, KEY, inputs


def prepare(history, start):
    required = {*KEY, "date", "units"}
    if not required.issubset(history.columns):
        raise ValueError(f"Missing columns: {sorted(required - set(history.columns))}")
    frame = history.copy()
    frame["date"] = pd.to_datetime(frame.date, format="%Y-%m-%d", errors="raise")
    if frame.date.isna().any():
        raise ValueError("Missing date")
    dates = pd.date_range(end=start - pd.Timedelta(days=1), periods=DAYS)
    frame = frame.loc[frame.date.isin(dates)].copy()
    if frame.empty or frame[KEY].isna().any().any():
        raise ValueError("Expected 84 days of history with store_id and item_id")
    if frame.duplicated(KEY + ["date"]).any():
        raise ValueError("Supply one record per store, product and day")
    frame["units"] = pd.to_numeric(frame.units)
    if "region_id" in frame and (frame.groupby("store_id").region_id.nunique() > 1).any():
        raise ValueError("A store has conflicting region labels")
    series = frame.pivot(index=KEY, columns="date", values="units").reindex(columns=dates)
    if series.isna().any().any():
        raise ValueError("Missing sales day. Record confirmed zero-sales days explicitly.")
    prices = np.full((len(series), 8), np.nan)
    if "price" in frame:
        frame["price"] = pd.to_numeric(frame.price)
        daily = frame.pivot(index=KEY, columns="date", values="price").reindex(
            index=series.index, columns=dates)
        # Align with the benchmark's completed price weeks, as of each Friday.
        prices = daily.loc[:, dates[dates.day_of_week == 4][-8:]].to_numpy(dtype=float)
    keys = series.index.to_frame(index=False)
    if "region_id" in frame:
        keys["region_id"] = keys.store_id.map(frame.groupby("store_id").region_id.first())
    keys["week_start"] = start.date().isoformat()
    return keys, inputs(series.to_numpy(dtype=float), prices)


def forecast(history, start, model_path=DEST / "model_1.txt", *, explain_predictions=False):
    if start.weekday() != 0 or start != start.normalize():
        raise ValueError("Use a Monday forecast start, YYYY-MM-DD")
    keys, x = prepare(history, start)
    model = lgb.Booster(model_file=str(model_path))
    keys["expected_units"] = model.predict(x, num_threads=8, validate_features=True)
    if explain_predictions:
        keys = keys.join(explain(model, x, keys["expected_units"]))
    return keys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("history", type=Path)
    parser.add_argument("--start", required=True, help="Monday YYYY-MM-DD")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--explain", action="store_true",
                        help="Include local SHAP explanations and feature multipliers")
    args = parser.parse_args()
    data = pd.read_csv(args.history, dtype={k: str for k in [*KEY, "region_id"]},
                       encoding="utf-8-sig")
    result = forecast(data, pd.Timestamp(args.start), explain_predictions=args.explain)
    result.to_csv(args.out, index=False, mode="x", encoding="utf-8-sig")
    print(f"Forecasted {len(result):,} store-item pairs in {args.out}")


if __name__ == "__main__":
    main()

