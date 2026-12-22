"""Demand forecast contract used by the Strategy Agent.

The contract describes what the agent needs, not how a model works. A future
model gets its own provider once its real code and output have been reviewed.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from math import isfinite
from typing import Callable, Iterable, Literal, Mapping, Protocol

from .adapters import PREDICTION_COLUMN
from .models import ProductCandidate

ForecastType = Literal["predicted", "mock", "unavailable"]


@dataclass(frozen=True)
class DemandForecast:
    product_id: str
    units: float | None  # None = no forecast, which is different from zero
    horizon_days: int
    reference_date: str
    source: str
    data_type: ForecastType

    def __post_init__(self) -> None:
        if self.horizon_days <= 0:
            raise ValueError("horizon_days must be > 0")
        if (self.units is None) != (self.data_type == "unavailable"):
            raise ValueError("units must be None only when data_type is 'unavailable'")
        if self.units is not None and not (isfinite(self.units) and self.units >= 0):
            raise ValueError("units must be a finite number >= 0")


class DemandForecastProvider(Protocol):
    def forecast(
        self, product_ids: Iterable[str], reference_date: str, horizon_days: int = 7
    ) -> dict[str, DemandForecast]:
        """Return one entry for every requested product."""
        ...


def _from_values(product_ids, values, reference_date, horizon_days, source, data_type):
    return {
        pid: DemandForecast(
            pid, values.get(pid), horizon_days, reference_date, source,
            data_type if values.get(pid) is not None else "unavailable",
        )
        for pid in product_ids
    }


class NoForecastProvider:
    """For shops without a usable demand model."""

    def forecast(self, product_ids, reference_date, horizon_days=7):
        return _from_values(
            product_ids, {}, reference_date, horizon_days, "none", "unavailable")


class MockForecastProvider:
    """Fixed values for tests and demos, always labelled as mock data."""

    def __init__(self, values: Mapping[str, float]):
        self._values = dict(values)

    def forecast(self, product_ids, reference_date, horizon_days=7):
        return _from_values(
            product_ids, self._values, reference_date, horizon_days, "mock", "mock")


class OlistLightGBMProvider:
    """Wraps the current predict_week() function without modifying it.

    The function is injected, so importing this module loads no dataset or model.
    """

    def __init__(self, predict_week: Callable):
        self._predict_week = predict_week

    def forecast(self, product_ids, reference_date, horizon_days=7):
        if horizon_days != 7:
            raise ValueError("The current LightGBM model only forecasts 7 days")

        predictions = self._predict_week(reference_date)
        if PREDICTION_COLUMN not in predictions.columns:
            raise ValueError(f"Missing prediction column: {PREDICTION_COLUMN}")

        column = predictions[PREDICTION_COLUMN]
        values = {str(pid): float(units) for pid, units in column.items()}
        return _from_values(
            product_ids, values, reference_date, horizon_days,
            "olist_lightgbm", "predicted")


def apply_forecasts(
    candidates: Iterable[ProductCandidate],
    forecasts: Mapping[str, DemandForecast],
) -> list[ProductCandidate]:
    """Set the weekly forecast of each product; no entry means unavailable."""
    result = []
    for candidate in candidates:
        forecast = forecasts.get(candidate.product_id)
        if forecast is not None and forecast.horizon_days != 7:
            raise ValueError("The scoring engine expects 7-day forecasts")
        result.append(replace(
            candidate,
            predicted_units_7d=forecast.units if forecast is not None else None,
        ))
    return result
