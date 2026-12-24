from functools import lru_cache

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, model_validator

from api.dependencies import shop_context
from api.settings import ROOT
from olist_simulation.code.lightgbm_model import SalesLightGBM

router = APIRouter(prefix="/api/ml-xai", dependencies=[Depends(shop_context)])


@lru_cache(maxsize=1)
def sales_model():
    return SalesLightGBM.load(ROOT / "olist_simulation/code/lightgbm_l1_sales_model.joblib")


class Scenario(BaseModel):
    units_sold_last_7_days: int = Field(ge=0)
    units_sold_last_30_days: int = Field(ge=0)
    units_sold_last_90_days: int = Field(ge=0)
    price: float = Field(ge=0, allow_inf_nan=False)
    freight_value: float = Field(ge=0, allow_inf_nan=False)
    product_category_name: str

    @model_validator(mode="after")
    def check_history(self):
        if not self.units_sold_last_7_days <= self.units_sold_last_30_days <= self.units_sold_last_90_days:
            raise ValueError("Les ventes cumulées doivent augmenter avec la durée.")
        return self


class Forecast(BaseModel):
    predicted_units: float
    baseline: float
    raw_prediction: float
    contributions: dict[str, float]


@router.get("/categories")
def categories() -> list[str]:
    return sales_model().category_categories_


@router.post("/forecast")
def forecast(scenario: Scenario) -> Forecast:
    model = sales_model()
    if scenario.product_category_name not in model.category_categories_:
        raise HTTPException(422, "Catégorie inconnue.")
    row = pd.DataFrame([scenario.model_dump()])
    effects = model.explain(row).iloc[0]
    return Forecast(
        predicted_units=float(model.predict(row)[0]),
        baseline=effects["baseline"],
        raw_prediction=float(effects.sum()),
        contributions=effects[model.feature_names].to_dict(),
    )
