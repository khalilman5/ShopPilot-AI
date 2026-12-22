"""Typed input/output contracts for the ShopPilot strategy engine.

The contracts deliberately distinguish missing data (None) from zero.
For example, stock_quantity=None means stock is unknown, while 0 means
that the product is confirmed out of stock.
"""

from dataclasses import dataclass, field
from math import isfinite
from numbers import Integral, Real
from typing import Literal, get_args

Objective = Literal["increase_sales", "clear_stock", "increase_engagement"]
BusinessType = Literal[
    "fashion", "beauty", "electronics", "food", "home_decor", "general_retail", "other"
]
Channel = Literal["instagram", "tiktok", "facebook", "whatsapp", "email", "in_store"]
Language = Literal["fr", "ary"]  # French, Moroccan Darija
CustomerBasis = Literal["assumption", "customer_data"]

OBJECTIVES: tuple[str, ...] = get_args(Objective)
BUSINESS_TYPES: tuple[str, ...] = get_args(BusinessType)
CHANNELS: tuple[str, ...] = get_args(Channel)
LANGUAGES: tuple[str, ...] = get_args(Language)

# Maximum lengths of the profile's text fields.
TEXT_LIMITS = {
    "business_name": 120,
    "city": 80,
    "sector": 80,
    "description": 500,
    "target_customers": 300,
}


class ProfileFieldError(ValueError):
    """Invalid business profile value; `field` names the field to correct."""

    def __init__(self, field_name: str, message: str) -> None:
        super().__init__(f"{field_name} {message}")
        self.field = field_name


@dataclass(frozen=True)
class ProductCandidate:
    product_id: str
    name: str
    predicted_units_7d: float | None  # None = no forecast available
    units_sold_7d: float = 0.0
    units_sold_30d: float = 0.0
    stock_quantity: int | None = None
    # Raw engagement rate in % (0..100). The engine compares it within the shop.
    engagement_score: float | None = None
    price: float | None = None
    category: str | None = None

    def __post_init__(self) -> None:
        if not self.product_id.strip():
            raise ValueError("product_id must not be empty")
        if not self.name.strip():
            raise ValueError("name must not be empty")
        # NaN and infinity are invalid measurements, never a value to compare.
        for name in ("predicted_units_7d", "units_sold_7d", "units_sold_30d",
                     "engagement_score", "price"):
            value = getattr(self, name)
            if value is not None and not (isinstance(value, Real) and isfinite(value)):
                raise ValueError(f"{name} must be a finite number")
        if self.predicted_units_7d is not None and self.predicted_units_7d < 0:
            raise ValueError("predicted_units_7d must be >= 0")
        if self.units_sold_7d < 0 or self.units_sold_30d < 0:
            raise ValueError("historical sales must be >= 0")
        if self.stock_quantity is not None and self.stock_quantity < 0:
            raise ValueError("stock_quantity must be >= 0 or None")
        if self.engagement_score is not None and not 0 <= self.engagement_score <= 100:
            raise ValueError("engagement_score must be between 0 and 100")
        if self.price is not None and self.price < 0:
            raise ValueError("price must be >= 0 or None")


@dataclass(frozen=True)
class BusinessProfile:
    business_name: str
    market: str = "Morocco"
    objectives: tuple[Objective, ...] = (
        "increase_sales",
        "clear_stock",
        "increase_engagement",
    )
    budget_mad: float = 0.0
    available_minutes: int = 120  # Per week
    # Relative importance, equal by default; weights are normalized by the engine.
    objective_weights: dict[str, float] = field(default_factory=lambda: {
        "increase_sales": 1.0,
        "clear_stock": 1.0,
        "increase_engagement": 1.0,
    })
    # Optional context for the strategy modules. None always means "not provided".
    # None of these fields is used by the product scoring engine.
    city: str | None = None
    business_type: BusinessType | None = None
    sector: str | None = None
    description: str | None = None
    preferred_language: Language = "fr"
    available_channels: tuple[Channel, ...] | None = None  # () = uses no channel
    target_customers: str | None = None
    target_customers_basis: CustomerBasis = "assumption"
    # Channel prerequisites: True = yes, False = no, None = not provided.
    has_physical_store: bool | None = None
    has_customer_contacts: bool | None = None  # Customers who agreed to be contacted

    def __post_init__(self) -> None:
        for name in TEXT_LIMITS:
            self._clean_text(name)
        if self.business_name is None:
            raise ProfileFieldError("business_name", "must not be empty")

        self._check_number("budget_mad", Real)
        self._check_number("available_minutes", Integral)

        self._check_choices("objectives", OBJECTIVES)
        if not self.objectives:
            raise ProfileFieldError("objectives", "must contain at least one objective")
        self._check_weights()

        if self.available_channels is not None:
            self._check_choices("available_channels", CHANNELS)
        if self.business_type is not None and self.business_type not in BUSINESS_TYPES:
            raise ProfileFieldError("business_type", "is not supported")
        if self.preferred_language not in LANGUAGES:
            raise ProfileFieldError("preferred_language", "is not supported")
        if self.target_customers_basis not in get_args(CustomerBasis):
            raise ProfileFieldError("target_customers_basis", "is not supported")
        for name in ("has_physical_store", "has_customer_contacts"):
            if not isinstance(getattr(self, name), (bool, type(None))):
                raise ProfileFieldError(name, "must be yes, no or not provided")

    def _clean_text(self, name: str) -> None:
        value = getattr(self, name)
        if value is None:
            return
        if not isinstance(value, str):
            raise ProfileFieldError(name, "must be text")
        value = value.strip()
        if len(value) > TEXT_LIMITS[name]:
            raise ProfileFieldError(name, f"must not exceed {TEXT_LIMITS[name]} characters")
        object.__setattr__(self, name, value or None)

    def _check_number(self, name: str, kind: type) -> None:
        value = getattr(self, name)
        if isinstance(value, bool) or not isinstance(value, kind):
            raise ProfileFieldError(name, "has an invalid type")
        if not isfinite(value) or value < 0:
            raise ProfileFieldError(name, "must be a finite number >= 0")

    def _check_choices(self, name: str, allowed: tuple[str, ...]) -> None:
        value = getattr(self, name)
        if not isinstance(value, (tuple, list)):
            raise ProfileFieldError(name, "must be a list of choices")
        if any(item not in allowed for item in value):
            raise ProfileFieldError(name, "contains an unsupported value")
        if len(set(value)) != len(value):
            raise ProfileFieldError(name, "contains duplicates")
        object.__setattr__(self, name, tuple(value))

    def _check_weights(self) -> None:
        weights = self.objective_weights
        if not isinstance(weights, dict):
            raise ProfileFieldError("objective_weights", "must be a dictionary")
        for objective in self.objectives:
            weight = weights.get(objective)
            if isinstance(weight, bool) or not isinstance(weight, Real):
                raise ProfileFieldError("objective_weights", f"has no valid weight for {objective}")
            if not isfinite(weight) or weight < 0:
                raise ProfileFieldError("objective_weights", "must contain finite numbers >= 0")
        if sum(weights[o] for o in self.objectives) <= 0:
            raise ProfileFieldError("objective_weights", "must have a positive total")


Criterion = Literal["demand", "trend", "stock", "engagement"]
DataStatus = Literal["complete", "partial", "none"]


@dataclass(frozen=True)
class ScoreContribution:
    """One row of a product's score: total_score = sum(contribution) of its rows."""

    criterion: Criterion
    objective: Objective
    status: Literal["known", "missing"]
    normalized_score: float | None  # 0..100 on the shop's scale; None when missing
    value_used: float  # normalized_score, or the neutral value 50 when missing
    weight: float  # Share of the total score; the rows' weights sum to 1
    contribution: float  # weight * value_used


@dataclass(frozen=True)
class ProductScore:
    product_id: str
    name: str
    total_score: float  # Used for ranking; adjusted for incomplete data
    demand_score: float | None
    stock_score: float | None
    engagement_score: float | None
    trend_score: float
    eligible_for_promotion: bool
    reasons: tuple[str, ...]
    warnings: tuple[str, ...]
    data_coverage: float = 1.0  # Share of the active weights with known data
    known_criteria_score: float = 0.0  # Score on known criteria only
    # complete: every weighted criterion is measured; partial: some are not (their
    # weight uses the neutral value 50); none: no weighted criterion is measured.
    data_status: DataStatus = "complete"
    contributions: tuple[ScoreContribution, ...] = ()


@dataclass(frozen=True)
class StrategyResult:
    business_name: str
    objective_weights_used: dict[str, float]
    ranked_products: tuple[ProductScore, ...]
    data_gaps: tuple[str, ...]
    decision_notes: tuple[str, ...]
    selected_objectives: tuple[Objective, ...] = ()
    evaluable_objectives: tuple[Objective, ...] = ()
    unavailable_objectives: tuple[Objective, ...] = ()

    @property
    def recommended_product(self) -> ProductScore | None:
        """Best product that may be promoted, or None if there is none."""
        return next(
            (p for p in self.ranked_products if p.eligible_for_promotion), None
        )
