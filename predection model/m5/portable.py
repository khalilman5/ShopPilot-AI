"""Seven-day forecasts for a new store, using only its own prior observations."""
import json
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd

from benchmark import CUTOFF, KEY, OUT, WEEK, load, score

DEST = OUT / "portable"
DAYS = 84
METHODS = ["last_week", "four_week_mean", "portable"]


def inputs(daily, weekly_prices):
    """Rows are independent store-item series ordered oldest to newest."""
    if daily.shape != (len(daily), DAYS) or weekly_prices.shape != (len(daily), 8):
        raise ValueError("Expected 84 daily unit counts and eight weekly prices per series")
    if not np.isfinite(daily).all() or (daily < 0).any():
        raise ValueError("Supply nonnegative observed units, including explicit zero days")
    if np.isinf(weekly_prices).any() or (weekly_prices <= 0).any():
        raise ValueError("Use positive prices or leave them missing")
    sales = daily.reshape(-1, 12, WEEK).sum(axis=2)
    x = {f"lag_{k}": sales[:, -k] for k in range(1, 5)}
    for n in (4, 12):
        window = sales[:, -n:]
        x[f"mean_{n}"] = window.mean(axis=1)
        x[f"std_{n}"] = window.std(axis=1)
        x[f"active_weeks_{n}"] = (window > 0).sum(axis=1)
    x["active_days_28"] = (daily[:, -28:] > 0).sum(axis=1)
    x["change_4"] = x["mean_4"] - sales[:, -8:-4].mean(axis=1)
    x["days_since_sale"] = DAYS - np.max(
        np.where(daily > 0, np.arange(DAYS), -1), axis=1)
    x["peak_day_28"] = daily[:, -28:].max(axis=1)
    x["recent_3_days"] = daily[:, -3:].sum(axis=1)
    prices = weekly_prices.astype(float)
    mean = np.nansum(prices, axis=1) / np.maximum(1, np.isfinite(prices).sum(axis=1))
    # Rounding keeps ratios stable across currency scales.
    x["relative_price"] = np.round(prices[:, -1] / np.where(mean > 0, mean, np.nan), 5)
    x["price_change"] = np.round(prices[:, -1] / prices[:, -2] - 1, 5)
    return pd.DataFrame(x, dtype="float32")


def window(y, prices, t, rows):
    # Each M5 price describes a Saturday-Friday week. Use only completed weeks.
    past_prices = prices.loc[:, prices.columns < t].iloc[rows, -8:].to_numpy()
    return inputs(y[rows, t-DAYS:t], past_prices)


def splits(meta):
    stores = sorted(meta.store_id.unique())
    if len(stores) != 10:
        raise ValueError("Expected the ten M5 stores")
    for a, b in zip(stores[:5], stores[5:]):
        mask = meta.store_id.isin([a, b]).to_numpy()
        yield np.flatnonzero(~mask), np.flatnonzero(mask)


def measure(df, methods=METHODS):
    y = df.actual.to_numpy(float)
    result = []
    for method in methods:
        p = df[method].to_numpy(float)
        result.append(dict(method=method, rows=len(df), units=int(y.sum()),
                           forecast=float(p.sum()), wape=np.abs(y-p).sum()/y.sum(),
                           **score(y, p)))
    return pd.DataFrame(result)


def train_one(y, prices, rows):
    starts = range(CUTOFF - 52 * WEEK, CUTOFF, WEEK)
    x = pd.concat([window(y, prices, t, rows) for t in starts], ignore_index=True)
    target = np.concatenate([y[rows, t:t+WEEK].sum(axis=1) for t in starts])
    model = lgb.LGBMRegressor(objective="poisson", n_estimators=180, learning_rate=.05,
                              num_leaves=31, min_child_samples=100, random_state=42,
                              n_jobs=8, deterministic=True, force_col_wise=True, verbosity=-1)
    model.fit(x, target)
    return model


def main():
    meta, cal, y, prices = load()
    DEST.mkdir(parents=True, exist_ok=True)
    results, manifest = [], []
    for fold, (train, test) in enumerate(splits(meta), start=1):
        train_ids = sorted(meta.iloc[train].store_id.unique())
        test_ids = sorted(meta.iloc[test].store_id.unique())
        print(f"Run {fold}, excluded stores {test_ids}", flush=True)
        model = train_one(y, prices, train)
        path = DEST / f"model_{fold}.txt"
        model.booster_.save_model(str(path))
        frozen = lgb.Booster(model_file=str(path))
        manifest.append(dict(fold=fold, model=path.name, train=train_ids, test=test_ids,
                             training_rows=len(train)*52, features=frozen.feature_name()))
        batches = []
        for t in range(CUTOFF, len(cal), WEEK):
            x = window(y, prices, t, test)
            p = frozen.predict(x, num_threads=8, validate_features=True)
            np.testing.assert_allclose(p, model.predict(x))
            batches.append(meta.iloc[test][KEY].reset_index(drop=True).assign(
                fold=fold, week_start=cal.date.iloc[t].date().isoformat(),
                actual=y[test, t:t+WEEK].sum(axis=1), last_week=x.lag_1,
                four_week_mean=x.mean_4, portable=p))
        result = pd.concat(batches, ignore_index=True)
        print(measure(result).round(5).to_string(index=False), flush=True)
        results.append(result)

    report = pd.concat(results, ignore_index=True)
    keys = KEY + ["week_start"]
    if len(report) != 4*len(meta) or report.duplicated(keys).any():
        raise ValueError("Incomplete or duplicated forecasts")
    (DEST / "splits.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    report.to_csv(DEST / "predictions.csv", index=False)
    pooled = measure(report)
    print("All unseen stores", pooled.to_string(index=False), sep="\n")
    summary = [pooled.assign(group="all", value="all")]
    for group in ("fold", "store_id", "week_start"):
        for value, rows in report.groupby(group):
            summary.append(measure(rows).assign(group=group, value=value))
    pd.concat(summary, ignore_index=True).to_csv(DEST / "metrics.csv", index=False)


if __name__ == "__main__":
    main()

