"""
split_data.py
=============
ShopPilot AI - Split Dataset into Train (85%) and Test (15%)

Splits the sales prediction dataset chronologically into:
- 85% Training set (historical period: 2016-12-03 to 2018-06-09)
- 15% Testing set  (future out-of-time period: 2018-06-16 to 2018-08-18)

Preserves chronological ordering to prevent temporal data leakage.
Outputs to the 'data/' folder.
"""

import os
from pathlib import Path
import pandas as pd
import numpy as np

BASE_DIR = Path(__file__).parent
INPUT_CSV = BASE_DIR / "shop_pilot_sales_dataset.csv"
OUTPUT_DIR = BASE_DIR / "data"

OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

print(f"Loading {INPUT_CSV} ...")
df = pd.read_csv(INPUT_CSV)
print(f"Total rows: {len(df):,}")

# 1. Fill any residual NaN in price or freight_value
n_nan_price = df["price"].isna().sum()
n_nan_freight = df["freight_value"].isna().sum()

if n_nan_price > 0 or n_nan_freight > 0:
    print(f"Imputing {n_nan_price} missing price and {n_nan_freight} missing freight values...")
    # Category median fallback
    cat_price = df.groupby("product_category_name")["price"].transform("median")
    cat_freight = df.groupby("product_category_name")["freight_value"].transform("median")
    df["price"] = df["price"].fillna(cat_price)
    df["freight_value"] = df["freight_value"].fillna(cat_freight)

    # Global median fallback for any unrepresented category
    glob_price = df["price"].median()
    glob_freight = df["freight_value"].median()
    df["price"] = df["price"].fillna(glob_price).round(2)
    df["freight_value"] = df["freight_value"].fillna(glob_freight).round(2)

print(f"Price NaNs remaining: {df['price'].isna().sum()}")
print(f"Freight NaNs remaining: {df['freight_value'].isna().sum()}")

# 2. Rename 'unknown' category to 'other'
n_unknown = (df["product_category_name"] == "unknown").sum()
df["product_category_name"] = df["product_category_name"].replace({"unknown": "other"})
print(f"Renamed {n_unknown:,} 'unknown' category rows to 'other'. Total rows: {len(df):,}")

# 3. Chronological 85% / 15% Split
# Cutoff date: 2018-06-09 yields exactly 150,118 rows (85.02%) train and 26,445 rows (14.98%) test.
CUTOFF_DATE = "2018-06-09"

train_df = df[df["prediction_date"] <= CUTOFF_DATE].copy()
test_df = df[df["prediction_date"] > CUTOFF_DATE].copy()

# Ensure chronological ordering
train_df = train_df.sort_values(["product_id", "prediction_date"]).reset_index(drop=True)
test_df = test_df.sort_values(["product_id", "prediction_date"]).reset_index(drop=True)

train_path = OUTPUT_DIR / "train.csv"
test_path = OUTPUT_DIR / "test.csv"
full_clean_path = OUTPUT_DIR / "shop_pilot_sales_dataset.csv"

try:
    train_df.to_csv(train_path, index=False)
except PermissionError:
    print(f"\n[Warning] Could not update {train_path.name} because it is currently open in an application (e.g. Excel). Please close it so it can be updated.")

test_df.to_csv(test_path, index=False)
df.to_csv(full_clean_path, index=False)

print("\n=== Split Completed Successfully ===")
print(f"Folder: {OUTPUT_DIR}")
print(f"Train set: {train_path.name}")
print(f"  Rows: {len(train_df):,} ({len(train_df)/len(df)*100:.2f}%)")
print(f"  Date range: {train_df['prediction_date'].min()} to {train_df['prediction_date'].max()}")
print(f"  Unique prediction dates: {train_df['prediction_date'].nunique()}")
print(f"  Unique products: {train_df['product_id'].nunique():,}")
print(f"  Average target (units_sold_next_7_days): {train_df['units_sold_next_7_days'].mean():.4f}")

print(f"\nTest set: {test_path.name}")
print(f"  Rows: {len(test_df):,} ({len(test_df)/len(df)*100:.2f}%)")
print(f"  Date range: {test_df['prediction_date'].min()} to {test_df['prediction_date'].max()}")
print(f"  Unique prediction dates: {test_df['prediction_date'].nunique()}")
print(f"  Unique products: {test_df['product_id'].nunique():,}")
print(f"  Average target (units_sold_next_7_days): {test_df['units_sold_next_7_days'].mean():.4f}")

