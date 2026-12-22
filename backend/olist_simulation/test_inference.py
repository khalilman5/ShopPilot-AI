from pathlib import Path
import sys

import pandas as pd

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "original data"
sys.path.insert(0, str(ROOT / "code"))

from lightgbm_model import SalesLightGBM

orders = pd.read_csv(
    DATA / "olist_orders_dataset.csv",
    usecols=["order_id", "order_purchase_timestamp"],
    parse_dates=["order_purchase_timestamp"],
)
items = pd.read_csv(
    DATA / "olist_order_items_dataset.csv",
    usecols=["order_id", "product_id", "price", "freight_value"],
)
products = pd.read_csv(
    DATA / "olist_products_dataset.csv",
    usecols=["product_id", "product_category_name"],
)
translations = pd.read_csv(DATA / "product_category_name_translation.csv")

events = items.merge(orders, on="order_id")
categories = products.merge(
    translations, on="product_category_name", how="left"
).set_index("product_id")["product_category_name_english"]

model = SalesLightGBM.load(ROOT / "code" / "lightgbm_l1_sales_model.joblib")


def predict_week(date):
    cutoff = pd.Timestamp(date)
    past = events[events["order_purchase_timestamp"] < cutoff].copy()

    # Une ligne de commande Olist correspond ici à une unité.
    for days in (7, 30, 90):
        start = cutoff - pd.Timedelta(days=days)
        past[f"units_sold_last_{days}_days"] = (
            past["order_purchase_timestamp"] >= start
        ).astype(int)

    features = past.groupby("product_id").agg(
        units_sold_last_7_days=("units_sold_last_7_days", "sum"),
        units_sold_last_30_days=("units_sold_last_30_days", "sum"),
        units_sold_last_90_days=("units_sold_last_90_days", "sum"),
        price=("price", "median"),
        freight_value=("freight_value", "median"),
    )

    # On retient les produits commandés dans les 90 jours précédents.
    features = features[features["units_sold_last_90_days"] > 0].copy()
    features["product_category_name"] = features.index.map(categories)
    features["product_category_name"] = features["product_category_name"].fillna("other")

    features["predicted_units_sold_next_7_days"] = model.predict(features)
    return features.sort_values("predicted_units_sold_next_7_days", ascending=False)


categorie = "fashion_bags_accessories"
pred = "predicted_units_sold_next_7_days"
if __name__ == "__main__":

    for date in ("2018-06-16", "2018-06-23"):
        result = predict_week(date)

        # Résumé de toutes les catégories mode pour cette semaine.
        mode = result[
            result["product_category_name"].str.startswith("fashion_", na=False)
        ]

        resume = mode.groupby("product_category_name")[pred].agg(
            produits="size",
            predictions_positives=lambda valeurs: (valeurs > 0).sum(),
            meilleure_prediction="max",
        )

        print(f"\nCatégories mode — {date}")
        print(resume.sort_values("meilleure_prediction", ascending=False).to_string())

        # Détail de la catégorie choisie.
        selection = result[
            (result["product_category_name"] == categorie)
            & (result[pred] > 0)
        ]

        print(f"\n{date} — {categorie} — {len(selection)} prévisions positives")

        colonnes = ["units_sold_last_7_days", pred]
        print(selection[colonnes].head(3).round(4).to_string())