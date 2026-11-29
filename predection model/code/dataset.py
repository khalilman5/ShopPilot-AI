"""
code/dataset.py
===============
ShopPilot AI - Sales Dataset and DataLoader Module

Provides:
- SalesDataset: Tabular dataset with numerical scaling and categorical encoding.
  Inherits from torch.utils.data.Dataset if PyTorch is installed, or native base.
- TabularDataLoader / create_dataloader: Factory that returns torch.utils.data.DataLoader
  (if torch available) or a lightweight, zero-dependency batch iterator.
"""

from typing import List, Tuple, Dict, Optional, Union
import numpy as np
import pandas as pd
from sklearn.preprocessing import StandardScaler, LabelEncoder

# Check PyTorch availability
try:
    import torch
    from torch.utils.data import Dataset as _TorchDataset, DataLoader as _TorchDataLoader
    TORCH_AVAILABLE = True
except ImportError:
    TORCH_AVAILABLE = False
    _TorchDataset = object
    _TorchDataLoader = None


class BaseDataset(_TorchDataset):
    """Base class ensuring PyTorch compatibility when available."""
    pass


class SalesDataset(BaseDataset):
    """
    ShopPilot AI Tabular Dataset for Sales Forecasting.

    Features:
    - Numerical features: sales in the latest three consecutive 7-day periods,
      units_sold_last_30_days, units_sold_last_90_days, price, freight_value.
    - Categorical features: product_category_name (integer encoded).
    - Target: units_sold_next_7_days.
    """

    NUMERICAL_COLS = [
        "units_sold_last_7_days",
        "units_sold_8_to_14_days_ago",
        "units_sold_15_to_21_days_ago",
        "units_sold_last_30_days",
        "units_sold_last_90_days",
        "price",
        "freight_value",
    ]
    CATEGORICAL_COLS = ["product_category_name"]
    TARGET_COL = "units_sold_next_7_days"
    
    # Explicitly excluded from model features
    EXCLUDED_COLS = ["product_id", "prediction_date"]

    def __init__(
        self,
        df: pd.DataFrame,
        scaler: Optional[StandardScaler] = None,
        label_encoders: Optional[Dict[str, LabelEncoder]] = None,
        is_train: bool = True,
        return_dict: bool = False,
    ):
        """
        Args:
            df: DataFrame containing the features and target.
            scaler: StandardScaler instance (fitted on train if is_train=False).
            label_encoders: Dict of LabelEncoder instances for categorical features.
            is_train: If True, fits scaler and encoders. If False, only transforms.
            return_dict: If True, __getitem__ returns a dictionary; otherwise a tuple.
        """
        self.df = df.reset_index(drop=True)
        # Rename 'unknown' category to 'other' if present
        if "product_category_name" in self.df.columns:
            self.df["product_category_name"] = self.df["product_category_name"].replace({"unknown": "other"})
        self.is_train = is_train
        self.return_dict = return_dict

        # 1. Process Numerical Features
        num_data = self.df[self.NUMERICAL_COLS].values.astype(np.float32)
        if is_train:
            self.scaler = StandardScaler()
            self.numerical_features = self.scaler.fit_transform(num_data)
        else:
            if scaler is None:
                raise ValueError("Scaler must be provided for evaluation/validation set!")
            self.scaler = scaler
            self.numerical_features = self.scaler.transform(num_data).astype(np.float32)

        # 2. Process Categorical Features
        self.label_encoders = {} if label_encoders is None else label_encoders
        cat_encoded_list = []

        for col in self.CATEGORICAL_COLS:
            values = self.df[col].astype(str).values
            if is_train:
                le = LabelEncoder()
                encoded = le.fit_transform(values)
                self.label_encoders[col] = le
            else:
                le = self.label_encoders[col]
                # Handle unseen categories gracefully
                known = set(le.classes_)
                safe_values = np.array([v if v in known else le.classes_[0] for v in values])
                encoded = le.transform(safe_values)
            cat_encoded_list.append(encoded)

        self.categorical_features = np.column_stack(cat_encoded_list).astype(np.int64)

        # 3. Combine Features (Numerical + Categorical for standard models)
        self.all_features = np.column_stack([
            self.numerical_features,
            self.categorical_features.astype(np.float32)
        ]).astype(np.float32)

        # 4. Process Target
        if self.TARGET_COL in self.df.columns:
            self.targets = self.df[self.TARGET_COL].values.astype(np.float32)
        else:
            self.targets = np.zeros(len(self.df), dtype=np.float32)

    def __len__(self) -> int:
        return len(self.df)

    def __getitem__(self, idx: int):
        num_feat = self.numerical_features[idx]
        cat_feat = self.categorical_features[idx]
        all_feat = self.all_features[idx]
        target = self.targets[idx]

        if TORCH_AVAILABLE:
            num_feat = torch.from_numpy(num_feat)
            cat_feat = torch.from_numpy(cat_feat)
            all_feat = torch.from_numpy(all_feat)
            target = torch.tensor(target, dtype=torch.float32)

        if self.return_dict:
            return {
                "numerical": num_feat,
                "categorical": cat_feat,
                "features": all_feat,
                "target": target,
            }
        return all_feat, target


class TabularDataLoader:
    """
    Lightweight, high-performance batch iterator compatible with PyTorch DataLoader API.
    Used when PyTorch is not installed or for lightweight NumPy execution.
    """

    def __init__(
        self,
        dataset: SalesDataset,
        batch_size: int = 64,
        shuffle: bool = False,
        drop_last: bool = False,
    ):
        self.dataset = dataset
        self.batch_size = batch_size
        self.shuffle = shuffle
        self.drop_last = drop_last
        self.n_samples = len(dataset)

    def __len__(self) -> int:
        if self.drop_last:
            return self.n_samples // self.batch_size
        return (self.n_samples + self.batch_size - 1) // self.batch_size

    def __iter__(self):
        indices = np.arange(self.n_samples)
        if self.shuffle:
            np.random.shuffle(indices)

        for start_idx in range(0, self.n_samples, self.batch_size):
            end_idx = start_idx + self.batch_size
            if end_idx > self.n_samples:
                if self.drop_last:
                    break
                end_idx = self.n_samples

            batch_indices = indices[start_idx:end_idx]
            batch_items = [self.dataset[i] for i in batch_indices]

            # Collate batch
            if self.dataset.return_dict:
                batch_dict = {}
                for key in batch_items[0].keys():
                    stacked = np.stack([item[key] for item in batch_items])
                    batch_dict[key] = stacked
                yield batch_dict
            else:
                batch_x = np.stack([item[0] for item in batch_items])
                batch_y = np.stack([item[1] for item in batch_items])
                yield batch_x, batch_y


def create_dataloader(
    dataset: SalesDataset,
    batch_size: int = 64,
    shuffle: bool = False,
    drop_last: bool = False,
    num_workers: int = 0,
):
    """
    Factory function: returns torch.utils.data.DataLoader if PyTorch is available,
    otherwise returns TabularDataLoader.
    """
    if TORCH_AVAILABLE:
        return _TorchDataLoader(
            dataset,
            batch_size=batch_size,
            shuffle=shuffle,
            drop_last=drop_last,
            num_workers=num_workers,
        )
    return TabularDataLoader(
        dataset,
        batch_size=batch_size,
        shuffle=shuffle,
        drop_last=drop_last,
    )

