"""Train a seven-day M5 retail baseline and backtest four weekly forecasts."""
import hashlib
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pandas as pd
import lightgbm as lgb

ROOT = Path(__file__).resolve().parent
ARCHIVE = ROOT / "raw" / "m5.zip"
OUT = ROOT / "results"
SHA256 = "cc704ba15d6802f8262e6ec7d4c6041e4ad6366a94365e8c84f721e450eed774"
IDS = ["item_id", "dept_id", "cat_id", "store_id", "state_id"]
KEY = ["store_id", "item_id"]
CUTOFF = 1941  # zero-based offset for d_1942
WEEK = 7


def load():
    with ARCHIVE.open("rb") as handle:
        if hashlib.file_digest(handle, "sha256").hexdigest() != SHA256:
            raise ValueError("Unexpected M5 archive. Check the source in README.md.")
    with ZipFile(ARCHIVE) as z:
        def read(name, **options):
            with z.open(name) as f:
                return pd.read_csv(f, **options)

        cal = read("calendar.csv", parse_dates=["date"])
        sales = read("sales_train_evaluation.csv")
        held = read("sales_test_evaluation.csv")
        prices = read("sell_prices.csv", dtype={"sell_price": "float32"})
    if not sales[IDS].equals(held[IDS]) or sales.duplicated(KEY).any():
        raise ValueError("M5 identifiers are missing, duplicated or out of order")
    if len(cal) != CUTOFF + 28 or not cal.date.diff().dropna().eq(pd.Timedelta(days=1)).all():
        raise ValueError("Unexpected M5 calendar")
    days = [f"d_{i+1}" for i in range(len(cal))]
    y = np.concatenate([sales[days[:CUTOFF]].to_numpy(dtype=np.int32),
                        held[days[CUTOFF:]].to_numpy(dtype=np.int32)], axis=1)
    meta = sales[IDS].copy()
    # Index by day the price week ends. Only fully observed weeks enter features.
    ends = cal.reset_index().groupby("wm_yr_wk")["index"].max()
    price = prices.pivot(index=KEY, columns="wm_yr_wk", values="sell_price")
    price = price.reindex(index=pd.MultiIndex.from_frame(meta[KEY]), columns=ends.index)
    price.columns = ends.to_numpy()
    return meta, cal, y, price


def features(meta, cal, history, prices):
    """history ends the day before the forecast. Calendar dates are known ahead."""
    t = history.shape[1]
    if t < 364 or t + WEEK > len(cal):
        raise ValueError("Need 52 past weeks and seven calendar days")
    x = meta[["store_id", "dept_id"]].astype("category")
    last = history[:, -84:].reshape(len(meta), 12, WEEK).sum(axis=2)
    for k in (1, 2, 3, 4):
        x[f"lag_{k}"] = last[:, -k]
    x["mean_4"] = last[:, -4:].mean(axis=1)
    x["mean_12"] = last.mean(axis=1)
    x["std_12"] = last.std(axis=1)
    x["active_days_28"] = (history[:, -28:] > 0).sum(axis=1)
    x["year_ago"] = history[:, -364:-357].sum(axis=1)
    x["item_mean"] = x.groupby(meta.item_id).mean_4.transform("mean")
    x["store_mean"] = x.groupby(meta.store_id).mean_4.transform("mean")
    prior = prices.loc[:, prices.columns < t].iloc[:, -8:].to_numpy()
    x["price"] = prior[:, -1]
    avg = np.nansum(prior, axis=1) / np.maximum(np.isfinite(prior).sum(axis=1), 1)
    x["relative_price"] = prior[:, -1] / np.where(avg > 0, avg, np.nan)
    week = cal.iloc[t:t + WEEK]
    x["events"] = int(week[["event_name_1", "event_name_2"]].count().sum())
    x["snap_days"] = meta.state_id.map(
        {s: week[f"snap_{s}"].sum() for s in meta.state_id.unique()})
    return x


def score(actual, predicted):
    err = actual - predicted
    return dict(mae=np.abs(err).mean(), rmse=np.sqrt(np.mean(err**2)),
                r2=1 - np.sum(err**2) / np.sum((actual - actual.mean())**2),
                bias=predicted.sum() / actual.sum() - 1)


def main():
    meta, cal, y, prices = load()
    print(f"Loaded {len(meta):,} item-store pairs, {len(cal):,} days", flush=True)
    starts = range(CUTOFF - 52 * WEEK, CUTOFF, WEEK)
    train = pd.concat([features(meta, cal, y[:, :t], prices) for t in starts],
                      ignore_index=True)
    target = np.concatenate([y[:, t:t + WEEK].sum(axis=1) for t in starts])
    print(f"Training on {len(train):,} item-store weeks", flush=True)
    model = lgb.LGBMRegressor(objective="poisson", n_estimators=180, learning_rate=.05,
                              num_leaves=31, min_child_samples=100, random_state=42,
                              n_jobs=8, deterministic=True, force_col_wise=True, verbosity=-1)
    model.fit(train, target)
    OUT.mkdir(exist_ok=True)
    model.booster_.save_model(str(OUT / "model.txt"))
    saved = lgb.Booster(model_file=str(OUT / "model.txt"))
    reports = []
    for t in range(CUTOFF, len(cal), WEEK):
        x = features(meta, cal, y[:, :t], prices)
        p = saved.predict(x, num_threads=8)
        np.testing.assert_allclose(p, model.predict(x))
        reports.append(meta[KEY].assign(week_start=cal.date.iloc[t],
                                       actual=y[:, t:t + WEEK].sum(axis=1),
                                       last_week=x.lag_1, four_week_mean=x.mean_4,
                                       lightgbm=p))
    report = pd.concat(reports, ignore_index=True)
    report.to_csv(OUT / "weekly_predictions.csv", index=False)
    summary = []
    for label, rows in [("all", report), *report.groupby("week_start")]:
        for name in ("last_week", "four_week_mean", "lightgbm"):
            summary.append(dict(week_start=label, method=name,
                                **score(rows.actual.to_numpy(), rows[name].to_numpy())))
    scores = pd.DataFrame(summary)
    scores.to_csv(OUT / "metrics.csv", index=False)
    print(scores.to_string(index=False))


if __name__ == "__main__":
    main()

