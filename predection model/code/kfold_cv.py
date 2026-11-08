"""
code/kfold_cv.py
================
ShopPilot AI - K-Fold Cross-Validation Module

Provides:
- KFoldPipeline: Generator for K-Fold Cross-Validation with support for:
  1. "temporal" (TimeSeriesSplit): Gold standard for forecasting to prevent time leakage.
  2. "standard" (KFold): Standard random or sequential k-fold.
  3. "group" (GroupKFold): Grouped by product or date to test generalization.
"""

from typing import Generator, Tuple, Dict, Any, Optional
import pandas as pd
import numpy as np
from sklearn.model_selection import KFold, TimeSeriesSplit, GroupKFold

try:
    from .dataset import SalesDataset, create_dataloader
except ImportError:
    from dataset import SalesDataset, create_dataloader


class KFoldPipeline:
    """
    K-Fold Cross-Validation Pipeline for ShopPilot AI.

    Automates:
    - Fold generation according to chosen strategy
    - Leak-free preprocessing: fits scaler and label encoders strictly on train folds
    - Automatic instantiation of SalesDataset and DataLoader for each fold
    """

    SUPPORTED_STRATEGIES = ["temporal", "standard", "group"]

    def __init__(
        self,
        n_splits: int = 5,
        strategy: str = "temporal",
        shuffle: bool = False,
        random_state: int = 42,
        group_col: Optional[str] = "product_id",
    ):
        """
        Args:
            n_splits: Number of folds (K).
            strategy: 'temporal' (TimeSeriesSplit), 'standard' (KFold), or 'group' (GroupKFold).
            shuffle: Whether to shuffle (only valid for 'standard').
            random_state: Seed for reproducibility.
            group_col: Column name to group by if strategy='group'.
        """
        if strategy not in self.SUPPORTED_STRATEGIES:
            raise ValueError(
                f"Unknown strategy '{strategy}'. Supported: {self.SUPPORTED_STRATEGIES}"
            )

        self.n_splits = n_splits
        self.strategy = strategy
        self.shuffle = shuffle
        self.random_state = random_state
        self.group_col = group_col

        if strategy == "temporal":
            self.splitter = TimeSeriesSplit(n_splits=n_splits)
        elif strategy == "group":
            self.splitter = GroupKFold(n_splits=n_splits)
        else:  # standard
            self.splitter = KFold(
                n_splits=n_splits,
                shuffle=shuffle,
                random_state=random_state if shuffle else None,
            )

    def split(
        self,
        df: pd.DataFrame,
        batch_size: int = 64,
        return_dict: bool = False,
        num_workers: int = 0,
    ) -> Generator[Tuple[int, Any, Any, Dict[str, Any]], None, None]:
        """
        Yields (fold_idx, train_loader, val_loader, fold_info) for each fold.

        Args:
            df: Full training DataFrame (e.g. from data/train.csv).
            batch_size: Batch size for DataLoaders.
            return_dict: Whether dataset __getitem__ returns dictionary.
            num_workers: Number of workers for PyTorch DataLoader (if installed).
        """
        # Rename 'unknown' category to 'other' if present
        if "product_category_name" in df.columns:
            df["product_category_name"] = df["product_category_name"].replace({"unknown": "other"})

        # Ensure proper ordering
        if self.strategy == "temporal":
            # TimeSeriesSplit requires chronological sorting by date
            df = df.sort_values(["prediction_date", "product_id"]).reset_index(drop=True)
        else:
            df = df.reset_index(drop=True)

        groups = df[self.group_col].values if self.strategy == "group" else None

        split_generator = self.splitter.split(df, groups=groups)

        for fold_idx, (train_idx, val_idx) in enumerate(split_generator, start=1):
            train_sub = df.iloc[train_idx].copy().reset_index(drop=True)
            val_sub = df.iloc[val_idx].copy().reset_index(drop=True)

            # 1. Fit Preprocessors STRICTLY on Train Fold (Zero Data Leakage)
            train_dataset = SalesDataset(
                df=train_sub,
                is_train=True,
                return_dict=return_dict,
            )

            # 2. Transform Validation Fold with Train Preprocessors
            val_dataset = SalesDataset(
                df=val_sub,
                scaler=train_dataset.scaler,
                label_encoders=train_dataset.label_encoders,
                is_train=False,
                return_dict=return_dict,
            )

            # 3. Create DataLoaders
            train_loader = create_dataloader(
                train_dataset,
                batch_size=batch_size,
                shuffle=True,  # Shuffle within train batches
                drop_last=False,
                num_workers=num_workers,
            )

            val_loader = create_dataloader(
                val_dataset,
                batch_size=batch_size,
                shuffle=False,  # Never shuffle validation data
                drop_last=False,
                num_workers=num_workers,
            )

            # Metadata for tracking
            fold_info = {
                "fold": fold_idx,
                "strategy": self.strategy,
                "train_samples": len(train_sub),
                "val_samples": len(val_sub),
                "train_date_min": train_sub["prediction_date"].min() if "prediction_date" in train_sub else None,
                "train_date_max": train_sub["prediction_date"].max() if "prediction_date" in train_sub else None,
                "val_date_min": val_sub["prediction_date"].min() if "prediction_date" in val_sub else None,
                "val_date_max": val_sub["prediction_date"].max() if "prediction_date" in val_sub else None,
                "scaler": train_dataset.scaler,
                "label_encoders": train_dataset.label_encoders,
            }

            yield fold_idx, train_loader, val_loader, fold_info

    @staticmethod
    def get_eval_dataloader(
        eval_df: pd.DataFrame,
        scaler: Any,
        label_encoders: Dict[str, Any],
        batch_size: int = 64,
        return_dict: bool = False,
    ):
        """
        Prepares a DataLoader for evaluation or testing (e.g. data/test.csv)
        using the scaler and encoders fitted on a training fold.
        """
        eval_dataset = SalesDataset(
            df=eval_df,
            scaler=scaler,
            label_encoders=label_encoders,
            is_train=False,
            return_dict=return_dict,
        )
        return create_dataloader(
            eval_dataset,
            batch_size=batch_size,
            shuffle=False,
            drop_last=False,
        )

