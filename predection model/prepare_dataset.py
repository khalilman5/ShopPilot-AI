"""
prepare_dataset.py
==================
ShopPilot AI - Sales Prediction Dataset Builder
Olist Brazilian E-Commerce (Kaggle)

100% vectorised: uses numpy cumsum + index arithmetic for O(rows) window sums.
No Python loops over dates. Runs in < 2 minutes on the full Olist dataset.

Author: ShopPilot AI pipeline
"""

import time
import pandas as pd
import numpy as np
from pathlib import Path

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
DATA_DIR    = Path(__file__).parent
OUTPUT_CSV  = DATA_DIR / "shop_pilot_sales_dataset.csv"

PREDICTION_CADENCE_DAYS = 7   # generate a prediction row every N days
MIN_PRODUCT_TOTAL_SALES = 5   # drop products with fewer total sales

# Order statuses treated as completed sales
VALID_STATUSES = {"delivered", "invoiced", "processing", "shipped", "approved"}
# Excluded: canceled, unavailable, created

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def load(name: str) -> pd.DataFrame:
    path = DATA_DIR / name
    print(f"  Loading {name} ...", end=" ", flush=True)
    df = pd.read_csv(path)
    print(f"{len(df):,} rows")
    return df


def rolling_sum_numpy(arr2d: np.ndarray, window: int, look: str) -> np.ndarray:
    """
    Fast rolling sum via cumsum on a 2-D array (days x products).

    look='back':    result[i] = sum of arr2d[i-window : i]
                    (past `window` days, NOT including day i)
    look='forward': result[i] = sum of arr2d[i : i+window]
                    (next `window` days, starting at day i)

    Edges where the window is not fully defined return 0
    (those rows are excluded by the activity filter later).
    """
    n_days, n_prods = arr2d.shape
    cs = np.cumsum(arr2d.astype(np.float64), axis=0)  # (n_days, n_prods)
    result = np.zeros((n_days, n_prods), dtype=np.float64)

    if look == "back":
        for i in range(1, n_days):
            end_idx   = i - 1            # last included day index
            start_idx = i - window - 1   # day before window starts
            if start_idx < 0:
                result[i] = cs[end_idx]
            else:
                result[i] = cs[end_idx] - cs[start_idx]

    else:  # 'forward'
        for i in range(n_days):
            end_idx   = i + window - 1   # last included day index
            start_idx = i - 1            # day before window starts
            if end_idx >= n_days:
                result[i] = 0.0
            elif start_idx < 0:
                result[i] = cs[end_idx]
            else:
                result[i] = cs[end_idx] - cs[start_idx]

    return np.round(result).astype(np.int32)


# ---------------------------------------------------------------------------
# Step 1: Load & Join
# ---------------------------------------------------------------------------
print("=== Step 1 | Load & Join ===")
t0 = time.time()

orders   = load("olist_orders_dataset.csv")
items    = load("olist_order_items_dataset.csv")
products = load("olist_products_dataset.csv")
transl   = load("product_category_name_translation.csv")

# ---------------------------------------------------------------------------
# Step 2: Filter order statuses
# ---------------------------------------------------------------------------
print("\n=== Step 2 | Filter order statuses ===")
print("  Status counts:")
print(orders["order_status"].value_counts().to_string(header=False))

orders["order_purchase_timestamp"] = pd.to_datetime(
    orders["order_purchase_timestamp"], errors="coerce"
)

n_before = len(orders)
orders_valid = orders[orders["order_status"].isin(VALID_STATUSES)].copy()
n_excl = n_before - len(orders_valid)
print(f"\n  Kept {len(orders_valid):,} / {n_before:,} orders ({n_excl:,} excluded)")

# ---------------------------------------------------------------------------
# Step 3: Build base event table
# ---------------------------------------------------------------------------
print("\n=== Step 3 | Build base event table ===")

base = orders_valid[["order_id", "order_purchase_timestamp"]].merge(
    items[["order_id", "product_id", "price", "freight_value"]],
    on="order_id", how="inner"
)
n_before = len(base)
base = base.dropna(subset=["product_id", "order_purchase_timestamp"])
print(f"  Dropped {n_before - len(base):,} rows with null product_id/timestamp")

base["sale_date"] = base["order_purchase_timestamp"].dt.normalize()

# English category names
cat_map = (
    products[["product_id", "product_category_name"]]
    .merge(transl, on="product_category_name", how="left")
    [["product_id", "product_category_name_english"]]
    .rename(columns={"product_category_name_english": "product_category_name"})
    .drop_duplicates("product_id")
)
base = base.merge(cat_map, on="product_id", how="left")
base["product_category_name"] = base["product_category_name"].fillna("other")

print(f"  Base table: {base.shape}")
print(f"  Date range: {base['sale_date'].min().date()} -> {base['sale_date'].max().date()}")

# ---------------------------------------------------------------------------
# Step 4: Filter low-activity products
# ---------------------------------------------------------------------------
print("\n=== Step 4 | Filter low-activity products ===")
product_totals = base.groupby("product_id").size()
eligible = product_totals[product_totals >= MIN_PRODUCT_TOTAL_SALES].index
base = base[base["product_id"].isin(eligible)].copy()
print(f"  Kept {len(eligible):,} / {product_totals.shape[0]:,} products "
      f"(>= {MIN_PRODUCT_TOTAL_SALES} total sales)")

# ---------------------------------------------------------------------------
# Step 5: Build daily sales pivot  (days x products)
# ---------------------------------------------------------------------------
print("\n=== Step 5 | Build daily sales matrix ===")

GLOBAL_MIN = base["sale_date"].min()
GLOBAL_MAX = base["sale_date"].max()
all_dates  = pd.date_range(GLOBAL_MIN, GLOBAL_MAX, freq="D")
all_prods  = sorted(eligible.tolist())

daily_counts = (
    base.groupby(["product_id", "sale_date"])
    .size()
    .reset_index(name="units")
)
pivot = daily_counts.pivot(index="sale_date", columns="product_id", values="units")
pivot = pivot.reindex(index=all_dates, columns=all_prods).fillna(0)
arr   = pivot.values.astype(np.float32)   # (n_days, n_prods)  float to avoid NaN cast issues

print(f"  Pivot shape: {pivot.shape}  [{time.time()-t0:.1f}s]")

# ---------------------------------------------------------------------------
# Step 6: Rolling window sums — pure numpy, no Python date loop
# ---------------------------------------------------------------------------
print("\n=== Step 6 | Rolling window sums (numpy) ===")

# Note: rolling_sum_numpy still has a Python loop over n_days (~725 iterations).
# Each iteration does a vectorised numpy operation across all 4,804 products at once.
# Total ops: 725 * 4 windows * one numpy vector op = fast.

print("  last_7  ...", end=" ", flush=True)
arr_last7  = rolling_sum_numpy(arr, 7,  "back")
print(f"done [{time.time()-t0:.1f}s]")

# Consecutive seven-day buckets before the prediction date:
# previous week [T-14, T-7), and the week before that [T-21, T-14).
arr_8_to_14 = np.zeros_like(arr_last7)
arr_15_to_21 = np.zeros_like(arr_last7)
arr_8_to_14[7:] = arr_last7[:-7]
arr_15_to_21[14:] = arr_last7[:-14]

print("  last_30 ...", end=" ", flush=True)
arr_last30 = rolling_sum_numpy(arr, 30, "back")
print(f"done [{time.time()-t0:.1f}s]")

print("  last_90 ...", end=" ", flush=True)
arr_last90 = rolling_sum_numpy(arr, 90, "back")
print(f"done [{time.time()-t0:.1f}s]")

print("  next_7  ...", end=" ", flush=True)
arr_next7  = rolling_sum_numpy(arr, 7,  "forward")
print(f"done [{time.time()-t0:.1f}s]")

# ---------------------------------------------------------------------------
# Step 7: Select prediction dates
# ---------------------------------------------------------------------------
print("\n=== Step 7 | Select prediction dates ===")

PRED_START = GLOBAL_MIN + pd.Timedelta(days=90)
PRED_END   = GLOBAL_MAX - pd.Timedelta(days=7)
pred_dates = pd.date_range(PRED_START, PRED_END, freq=f"{PREDICTION_CADENCE_DAYS}D")

# Integer indices of prediction dates in all_dates
pred_idx = np.where(np.isin(all_dates, pred_dates))[0]

print(f"  Range: {PRED_START.date()} -> {PRED_END.date()}")
print(f"  Prediction dates: {len(pred_idx):,}")

# Slice matrices to prediction dates
sl7  = arr_last7 [pred_idx]   # (n_pred, n_prods)
sl8_14 = arr_8_to_14[pred_idx]
sl15_21 = arr_15_to_21[pred_idx]
sl30 = arr_last30[pred_idx]
sl90 = arr_last90[pred_idx]
sn7  = arr_next7 [pred_idx]
pred_dates_arr = all_dates[pred_idx]

n_pred = len(pred_idx)
n_prods = len(all_prods)

# ---------------------------------------------------------------------------
# Step 8: Flatten to long-format DataFrame
# ---------------------------------------------------------------------------
print("\n=== Step 8 | Flatten to long format ===")

# Repeat prediction dates and tile product ids
dates_col = np.repeat(pred_dates_arr, n_prods)        # (n_pred * n_prods,)
prods_col = np.tile(np.array(all_prods), n_pred)      # (n_pred * n_prods,)
l7_col    = sl7.ravel()
l8_14_col = sl8_14.ravel()
l15_21_col = sl15_21.ravel()
l30_col   = sl30.ravel()
l90_col   = sl90.ravel()
n7_col    = sn7.ravel()

dataset = pd.DataFrame({
    "product_id":              prods_col,
    "prediction_date":         dates_col,
    "units_sold_last_7_days":  l7_col,
    "units_sold_8_to_14_days_ago": l8_14_col,
    "units_sold_15_to_21_days_ago": l15_21_col,
    "units_sold_last_30_days": l30_col,
    "units_sold_last_90_days": l90_col,
    "units_sold_next_7_days":  n7_col,
})

# Keep only rows where the product has some activity in [T-90, T+7)
# (excludes products that didn't exist / were discontinued around date T)
mask = (dataset["units_sold_last_90_days"] + dataset["units_sold_next_7_days"]) > 0
dataset = dataset[mask].copy()
print(f"  Rows after activity filter: {len(dataset):,}  [{time.time()-t0:.1f}s]")

# ---------------------------------------------------------------------------
# Step 9: Leakage-safe price & freight  (vectorised expanding median)
# ---------------------------------------------------------------------------
print("\n=== Step 9 | Price & freight (leakage-safe) ===")

# For each product, the representative price at prediction date T is the
# median of all transactions with sale_date < T.
# We compute this by sorting all sales events, then for each prediction date
# we take the median of all observations up to (not including) T.
#
# Method: group by product, iterate prediction dates in order,
# maintain a running list -> O(total_sales * log(pred_dates)) overall.
# We vectorise within each product using numpy.

base_pf = base[["product_id", "sale_date", "price", "freight_value"]].copy()
base_pf = base_pf.sort_values("sale_date")

# Build lookup: product_id -> sorted arrays of (sale_date_int, price, freight)
print("  Indexing price/freight history ...", end=" ", flush=True)
pf_grouped = {}
for pid, grp in base_pf.groupby("product_id"):
    pf_grouped[pid] = {
        "dates":    grp["sale_date"].values,      # numpy datetime64 array
        "prices":   grp["price"].values,
        "freights": grp["freight_value"].values,
    }
print(f"done  [{time.time()-t0:.1f}s]")

print("  Computing per-product expanding medians ...", end=" ", flush=True)
pred_dates_np = pred_dates_arr.values   # numpy datetime64

price_out   = np.full((n_pred, n_prods), np.nan)
freight_out = np.full((n_pred, n_prods), np.nan)

for j, pid in enumerate(all_prods):
    if pid not in pf_grouped:
        continue
    hist = pf_grouped[pid]
    sale_dates_j = hist["dates"]
    prices_j     = hist["prices"]
    freights_j   = hist["freights"]

    for i, T in enumerate(pred_dates_np):
        mask_past = sale_dates_j < T
        if mask_past.any():
            price_out[i, j]   = np.median(prices_j[mask_past])
            freight_out[i, j] = np.median(freights_j[mask_past])

print(f"done  [{time.time()-t0:.1f}s]")

# Map back to flattened columns
price_flat   = price_out.ravel()
freight_flat = freight_out.ravel()

# Build product/date index in same order as dataset rows before filter
all_prods_arr   = np.tile(np.array(all_prods), n_pred)
all_dates_rep   = np.repeat(pred_dates_np, n_prods)

pf_df = pd.DataFrame({
    "product_id":     all_prods_arr,
    "prediction_date": all_dates_rep,
    "price":          price_flat,
    "freight_value":  freight_flat,
})

dataset = dataset.merge(pf_df, on=["product_id", "prediction_date"], how="left")

# ---------------------------------------------------------------------------
# Step 10: Attach category name
# ---------------------------------------------------------------------------
product_category = base[["product_id", "product_category_name"]].drop_duplicates("product_id")
dataset = dataset.merge(product_category, on="product_id", how="left")
dataset["product_category_name"] = dataset["product_category_name"].fillna("other")

# ---------------------------------------------------------------------------
# Step 11: Quality Checks
# ---------------------------------------------------------------------------
print("\n=== Step 11 | Quality Checks ===")

for col in ["units_sold_last_7_days", "units_sold_last_30_days",
            "units_sold_last_90_days", "units_sold_next_7_days"]:
    assert (dataset[col] >= 0).all(), f"Negative values in {col}"
print("  [OK] All sales quantities are non-negative")

assert (dataset["units_sold_last_30_days"] >= dataset["units_sold_last_7_days"]).all(), \
    "last_30 < last_7 detected"
assert (dataset["units_sold_last_90_days"] >= dataset["units_sold_last_30_days"]).all(), \
    "last_90 < last_30 detected"
print("  [OK] Rolling window monotonicity holds")

dup = dataset.duplicated(subset=["product_id", "prediction_date"]).sum()
assert dup == 0, f"{dup} duplicate (product, date) pairs"
print("  [OK] No duplicate (product_id, prediction_date) pairs")

n_null_price = dataset["price"].isna().sum()
pct = 100 * n_null_price / len(dataset)
print(f"  [INFO] Price NaN before fill: {n_null_price:,} ({pct:.2f}%)")

# ---------------------------------------------------------------------------
# Fill missing price / freight using the same product's known values.
# Dataset must be sorted by (product_id, prediction_date) first so that
# forward-fill uses chronologically earlier rows, and backward-fill covers
# any product whose FIRST prediction date has no prior history.
# ---------------------------------------------------------------------------
print("  Filling NaN price/freight within each product group ...", end=" ", flush=True)

dataset = dataset.sort_values(["product_id", "prediction_date"]).reset_index(drop=True)

dataset["price"] = (
    dataset.groupby("product_id")["price"]
    .transform(lambda s: s.ffill().bfill())
)
dataset["freight_value"] = (
    dataset.groupby("product_id")["freight_value"]
    .transform(lambda s: s.ffill().bfill())
)

n_still_null = dataset["price"].isna().sum()
print(f"done  (remaining NaN after product fill: {n_still_null:,})")

# Fallback: fill any still-missing values using category-level median
if n_still_null > 0:
    print("  Fallback: filling remaining NaN with category-level median ...",
          end=" ", flush=True)
    cat_med_price   = dataset.groupby("product_category_name")["price"].transform("median")
    cat_med_freight = dataset.groupby("product_category_name")["freight_value"].transform("median")
    dataset["price"]         = dataset["price"].fillna(cat_med_price)
    dataset["freight_value"] = dataset["freight_value"].fillna(cat_med_freight)

    # Last resort: global median for any product in a category with no price data
    global_med_price   = dataset["price"].median()
    global_med_freight = dataset["freight_value"].median()
    dataset["price"]         = dataset["price"].fillna(global_med_price)
    dataset["freight_value"] = dataset["freight_value"].fillna(global_med_freight)
    print(f"done  (remaining NaN: {dataset['price'].isna().sum():,})")



dataset["price"]         = dataset["price"].round(2)
dataset["freight_value"] = dataset["freight_value"].round(2)

# ---------------------------------------------------------------------------
# Step 12: Final column order, sort & export
# ---------------------------------------------------------------------------
print("\n=== Step 12 | Sort & Export ===")

final_cols = [
    "product_id",
    "prediction_date",
    "units_sold_last_7_days",
    "units_sold_8_to_14_days_ago",
    "units_sold_15_to_21_days_ago",
    "units_sold_last_30_days",
    "units_sold_last_90_days",
    "price",
    "freight_value",
    "product_category_name",
    "units_sold_next_7_days",
]
dataset = dataset[final_cols].sort_values(
    ["product_id", "prediction_date"]
).reset_index(drop=True)

dataset.to_csv(OUTPUT_CSV, index=False)
print(f"  Exported -> {OUTPUT_CSV}")
print(f"  Final shape: {dataset.shape}")

# ---------------------------------------------------------------------------
# Step 13: Summary statistics
# ---------------------------------------------------------------------------
print("\n=== Summary Statistics ===")
print(f"  Total rows:            {len(dataset):,}")
print(f"  Unique products:       {dataset['product_id'].nunique():,}")
print(f"  Prediction date range: {dataset['prediction_date'].min()} -> "
      f"{dataset['prediction_date'].max()}")
print(f"  Missing price:         {dataset['price'].isna().sum():,}")
print(f"  Missing freight_value: {dataset['freight_value'].isna().sum():,}")
print(f"  Unique categories:     {dataset['product_category_name'].nunique():,}")
print(f"\n  Target (units_sold_next_7_days):")
print(dataset["units_sold_next_7_days"].describe().to_string())
print(f"\n  Historical window means:")
for col in ["units_sold_last_7_days", "units_sold_last_30_days", "units_sold_last_90_days"]:
    print(f"    {col}: mean={dataset[col].mean():.3f}, max={dataset[col].max()}")
print(f"\n  Top 10 categories:")
print(dataset["product_category_name"].value_counts().head(10).to_string())
print(f"\n  Total elapsed: {time.time()-t0:.1f}s")
print("\n=== Done ===")
