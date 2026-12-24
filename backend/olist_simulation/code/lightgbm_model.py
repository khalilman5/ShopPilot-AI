"""
code/lightgbm_model.py
======================
ShopPilot AI - LightGBM Model for Sales Prediction

Features:
- Numeric: units_sold_last_7_days, units_sold_last_30_days,
           units_sold_last_90_days, price, freight_value
- Categorical: product_category_name
- Excluded: product_id, prediction_date
- Target: units_sold_next_7_days
"""

from typing import Dict, List, Optional, Tuple, Union
from pathlib import Path
import json
import joblib
import numpy as np
import pandas as pd
import lightgbm as lgb
from sklearn.metrics import mean_absolute_error, root_mean_squared_error, r2_score


class SalesLightGBM:
    """
    LightGBM Sales Forecasting Model for ShopPilot AI.
    
    Predicts units_sold_next_7_days based on rolling sales history,
    price, freight cost, and product category.
    """

    NUMERICAL_FEATURES: List[str] = [
        "units_sold_last_7_days",
        "units_sold_last_30_days",
        "units_sold_last_90_days",
        "price",
        "freight_value",
    ]
    CATEGORICAL_FEATURES: List[str] = [
        "product_category_name",
    ]
    EXCLUDED_FEATURES: List[str] = [
        "product_id",
        "prediction_date",
    ]
    TARGET_COL: str = "units_sold_next_7_days"

    def __init__(
        self,
        objective: str = "regression_l1",
        n_estimators: int = 500,
        learning_rate: float = 0.05,
        num_leaves: int = 31,
        max_depth: int = -1,
        subsample: float = 0.8,
        colsample_bytree: float = 0.8,
        random_state: int = 42,
        **kwargs,
    ):
        """
        Args:
            objective: Loss objective ('tweedie', 'regression', 'poisson', 'regression_l1').
            n_estimators: Maximum number of boosting trees.
            learning_rate: Boosting learning rate.
            num_leaves: Maximum tree leaves for base learners.
            max_depth: Maximum tree depth (-1 for no limit).
            subsample: Subsample ratio of the training instance.
            colsample_bytree: Subsample ratio of columns when constructing each tree.
            random_state: Random number seed.
            **kwargs: Extra parameters passed to LGBMRegressor.
        """
        self.objective = objective
        self.params = {
            "objective": objective,
            "n_estimators": n_estimators,
            "learning_rate": learning_rate,
            "num_leaves": num_leaves,
            "max_depth": max_depth,
            "subsample": subsample,
            "colsample_bytree": colsample_bytree,
            "random_state": random_state,
            "verbose": -1,
            **kwargs,
        }
        self.feature_names = self.NUMERICAL_FEATURES + self.CATEGORICAL_FEATURES
        self.model: Optional[lgb.LGBMRegressor] = None
        self.category_categories_: Optional[List[str]] = None

    def _prepare_data(
        self, df: pd.DataFrame, fit_categories: bool = False
    ) -> Tuple[pd.DataFrame, Optional[pd.Series]]:
        """
        Extracts features (X) and target (y), ensuring product_id and
        prediction_date are excluded and categorical columns are typed.
        """
        # Ensure 'unknown' is mapped to 'other' if present
        df_copy = df.copy()
        if "product_category_name" in df_copy.columns:
            df_copy["product_category_name"] = df_copy["product_category_name"].replace(
                {"unknown": "other"}
            )

        # Categorical typing
        if fit_categories:
            cats = sorted(df_copy["product_category_name"].astype(str).unique())
            if "other" not in cats:
                cats.append("other")
            self.category_categories_ = cats

        cat_dtype = pd.CategoricalDtype(categories=self.category_categories_, ordered=False)
        df_copy["product_category_name"] = df_copy["product_category_name"].astype(cat_dtype)

        # Features X: only the 6 defined features
        X = df_copy[self.feature_names]

        # Target y
        y = df_copy[self.TARGET_COL] if self.TARGET_COL in df_copy.columns else None

        return X, y

    def fit(
        self,
        train_df: pd.DataFrame,
        eval_df: Optional[pd.DataFrame] = None,
        early_stopping_rounds: Optional[int] = 30,
    ) -> "SalesLightGBM":
        """
        Fits the LightGBM model on training data.
        """
        X_train, y_train = self._prepare_data(train_df, fit_categories=True)

        self.model = lgb.LGBMRegressor(**self.params)

        callbacks = []
        eval_set = None
        if eval_df is not None:
            X_val, y_val = self._prepare_data(eval_df, fit_categories=False)
            eval_set = [(X_val, y_val)]
            if early_stopping_rounds:
                callbacks.append(lgb.early_stopping(stopping_rounds=early_stopping_rounds, verbose=False))

        self.model.fit(
            X_train,
            y_train,
            eval_set=eval_set,
            callbacks=callbacks if callbacks else None,
        )
        return self

    def predict(self, df: pd.DataFrame) -> np.ndarray:
        """
        Predicts units_sold_next_7_days for input DataFrame.
        Enforces non-negative sales (clips at 0).
        """
        if self.model is None:
            raise ValueError("Model is not fitted yet. Call fit() first.")
        X, _ = self._prepare_data(df, fit_categories=False)
        preds = self.model.predict(X)
        return np.clip(preds, 0, None)

    def explain(self, df: pd.DataFrame) -> pd.DataFrame:
        """Signed TreeSHAP contributions in units, before the forecast's zero floor."""
        if self.model is None:
            raise ValueError("Model is not fitted yet. Call fit() first.")
        features, _ = self._prepare_data(df)
        values = self.model.booster_.predict(features, pred_contrib=True)
        return pd.DataFrame(values, index=df.index, columns=[*self.feature_names, "baseline"])

    def evaluate(self, df: pd.DataFrame) -> Dict[str, float]:
        """
        Evaluates predictions against true targets in df.
        Returns MAE, RMSE, and R2.
        """
        if self.TARGET_COL not in df.columns:
            raise ValueError(f"Target column '{self.TARGET_COL}' not found in df.")
        preds = self.predict(df)
        y_true = df[self.TARGET_COL].values
        return {
            "mae": float(mean_absolute_error(y_true, preds)),
            "rmse": float(root_mean_squared_error(y_true, preds)),
            "r2": float(r2_score(y_true, preds)),
        }

    def get_feature_importances(self) -> pd.DataFrame:
        """
        Returns feature importances by split count and total gain.
        """
        if self.model is None:
            raise ValueError("Model is not fitted yet.")
        booster = self.model.booster_
        split_imp = booster.feature_importance(importance_type="split")
        gain_imp = booster.feature_importance(importance_type="gain")
        df_imp = pd.DataFrame({
            "feature": self.feature_names,
            "importance_split": split_imp,
            "importance_gain": np.round(gain_imp, 2),
        }).sort_values("importance_gain", ascending=False).reset_index(drop=True)
        return df_imp

    def cross_validate(
        self,
        train_df: pd.DataFrame,
        n_splits: int = 5,
        strategy: str = "temporal",
        early_stopping_rounds: int = 30,
    ) -> Dict[str, Union[float, List[Dict[str, float]]]]:
        """
        Runs K-Fold Cross-Validation across temporal or standard folds.
        """
        from sklearn.model_selection import TimeSeriesSplit, KFold

        df_sorted = train_df.copy()
        if "product_category_name" in df_sorted.columns:
            df_sorted["product_category_name"] = df_sorted["product_category_name"].replace(
                {"unknown": "other"}
            )

        if strategy == "temporal":
            df_sorted = df_sorted.sort_values(["prediction_date", "product_id"]).reset_index(drop=True)
            splitter = TimeSeriesSplit(n_splits=n_splits)
        else:
            splitter = KFold(n_splits=n_splits, shuffle=True, random_state=42)

        fold_metrics = []
        for fold, (train_idx, val_idx) in enumerate(splitter.split(df_sorted), start=1):
            train_sub = df_sorted.iloc[train_idx]
            val_sub = df_sorted.iloc[val_idx]

            fold_model = SalesLightGBM(**{k: v for k, v in self.params.items() if k != "verbose"})
            fold_model.fit(
                train_sub,
                eval_df=val_sub,
                early_stopping_rounds=early_stopping_rounds,
            )
            metrics = fold_model.evaluate(val_sub)
            metrics["fold"] = fold
            fold_metrics.append(metrics)

        avg_mae = float(np.mean([m["mae"] for m in fold_metrics]))
        avg_rmse = float(np.mean([m["rmse"] for m in fold_metrics]))
        avg_r2 = float(np.mean([m["r2"] for m in fold_metrics]))

        return {
            "fold_metrics": fold_metrics,
            "cv_mae_mean": avg_mae,
            "cv_mae_std": float(np.std([m["mae"] for m in fold_metrics])),
            "cv_rmse_mean": avg_rmse,
            "cv_rmse_std": float(np.std([m["rmse"] for m in fold_metrics])),
            "cv_r2_mean": avg_r2,
        }

    def save(self, filepath: Union[str, Path]) -> None:
        """
        Saves the fitted model and category metadata.
        """
        filepath = Path(filepath)
        filepath.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump({
            "model": self.model,
            "params": self.params,
            "category_categories_": self.category_categories_,
            "feature_names": self.feature_names,
        }, filepath)

    @classmethod
    def load(cls, filepath: Union[str, Path]) -> "SalesLightGBM":
        """
        Loads a saved SalesLightGBM model from disk.
        """
        data = joblib.load(filepath)
        instance = cls(**data["params"])
        instance.model = data["model"]
        instance.category_categories_ = data["category_categories_"]
        instance.feature_names = data["feature_names"]
        return instance


if __name__ == "__main__":
    import sys
    base_dir = Path(__file__).parent.parent
    train_path = base_dir / "data" / "train.csv"
    test_path = base_dir / "data" / "test.csv"

    print("=" * 60)
    print("ShopPilot AI - LightGBM Sales Prediction Model")
    print("=" * 60)

    train_data = pd.read_csv(train_path)
    test_data = pd.read_csv(test_path)
    print(f"Loaded Train: {len(train_data):,} rows | Test: {len(test_data):,} rows")

    # Initialize model
    model = SalesLightGBM(
        objective="regression_l1",
        n_estimators=500,
        learning_rate=0.03,
        num_leaves=31,
        subsample=0.8,
        colsample_bytree=0.8,
    )

    # 1. 5-Fold Temporal Cross-Validation
    print("\nRunning 5-Fold Temporal Cross-Validation on Train split ...")
    cv_results = model.cross_validate(train_data, n_splits=5, strategy="temporal")
    for f in cv_results["fold_metrics"]:
        print(f"  Fold {f['fold']}: MAE={f['mae']:.4f}, RMSE={f['rmse']:.4f}, R2={f['r2']:.4f}")
    print(f"Average CV: MAE={cv_results['cv_mae_mean']:.4f} +/- {cv_results['cv_mae_std']:.4f} | "
          f"RMSE={cv_results['cv_rmse_mean']:.4f} +/- {cv_results['cv_rmse_std']:.4f}")

    # 2. Fit on full train data and evaluate on unseen test data
    print("\nTraining on full train set and evaluating on out-of-time test set ...")
    model.fit(train_data)
    test_metrics = model.evaluate(test_data)
    print(f"Test Set Evaluation:")
    print(f"  MAE:  {test_metrics['mae']:.4f}")
    print(f"  RMSE: {test_metrics['rmse']:.4f}")
    print(f"  R2:   {test_metrics['r2']:.4f}")

    # 3. Feature Importances
    print("\nFeature Importances (by total gain):")
    imp_df = model.get_feature_importances()
    for _, row in imp_df.iterrows():
        print(f"  {row['feature']:<25}: Gain={row['importance_gain']:>12,.2f} | Splits={row['importance_split']}")

    # 4. Save Model
    save_path = base_dir / "code" / "lightgbm_l1_sales_model.joblib"
    model.save(save_path)
    print(f"\nModel saved to: {save_path.name}")


