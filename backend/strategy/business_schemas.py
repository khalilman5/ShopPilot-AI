"""Request and response schemas of the Business Management service (Part 1).

The API exposes them as they are (Pydantic v2). Missing information is always
None, never zero: stock_quantity=None means "unknown", 0 means "out of stock".
See docs/BUSINESS_API.md.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .models import BusinessType, Channel, CustomerBasis, Language, Objective
from .schemas import SIMULATION_WEEKS, ServiceError, SimulationWeek

MAX_CATALOGUE_ROWS = 2000


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class _Input(BaseModel):
    # Strict: no silent conversion (true is not 1, "12" is not 12).
    model_config = ConfigDict(extra="forbid", strict=True)


# ---------- options ----------

class Choice(_Model):
    value: str
    label: str  # French label shown to the merchant


class ProfileDefaults(_Model):
    """Values the profile form starts from when no profile is saved (BusinessProfile defaults)."""

    objectives: tuple[Objective, ...]
    objective_weights: dict[str, float]
    budget_mad: float
    available_minutes: int
    preferred_language: Language
    target_customers_basis: CustomerBasis


class OptionsResponse(_Model):
    status: Literal["ok"] = "ok"
    business_types: tuple[Choice, ...]
    objectives: tuple[Choice, ...]
    channels: tuple[Choice, ...]
    languages: tuple[Choice, ...]
    text_limits: dict[str, int]  # Maximum length of each text field of the profile
    simulation_weeks: tuple[str, ...] = SIMULATION_WEEKS
    profile_defaults: ProfileDefaults


# ---------- profile ----------

class ProfileInput(_Input):
    """The whole profile, as the merchant enters it. Replaces the saved profile.

    Types are checked here; values (lengths, ranges, duplicates, weights) are checked
    by BusinessProfile, which returns the French message for the field to correct.
    """

    business_name: str
    city: str | None = None
    business_type: BusinessType | None = None
    sector: str | None = None
    description: str | None = None
    preferred_language: Language = "fr"
    objectives: list[Objective]
    objective_weights: dict[str, float] | None = None  # None: equal importance
    budget_mad: float = 0.0
    available_minutes: int = 120
    available_channels: list[Channel] | None = None  # None: not provided, []: no channel
    target_customers: str | None = None
    target_customers_basis: CustomerBasis = "assumption"
    has_physical_store: bool | None = None
    has_customer_contacts: bool | None = None


class ProfileData(_Model):
    """The saved profile (profile_to_dict)."""

    version: int
    business_name: str
    market: str
    objectives: tuple[Objective, ...]
    budget_mad: float
    available_minutes: int
    objective_weights: dict[str, float]
    city: str | None
    business_type: BusinessType | None
    sector: str | None
    description: str | None
    preferred_language: Language
    available_channels: tuple[Channel, ...] | None
    target_customers: str | None
    target_customers_basis: CustomerBasis
    has_physical_store: bool | None
    has_customer_contacts: bool | None


class ProfileResponse(_Model):
    status: Literal["ok", "error"]
    # saved: a usable profile; not_saved: nothing saved yet; unreadable: saved but unusable.
    state: Literal["saved", "not_saved", "unreadable"] | None = None
    profile: ProfileData | None = None
    missing_information: tuple[str, ...] = ()  # French labels of optional fields left empty
    updated_at: str | None = None
    message: str | None = None  # French, when state is not "saved"
    error: ServiceError | None = None


# ---------- channels ----------

class ChannelOut(_Model):
    channel_id: str
    name: str
    level: Literal["prioritaire", "recommande", "a_verifier", "secondaire", "non_adapte"]
    level_label: str
    suitability_score: int = Field(ge=0, le=100)
    data_coverage: float = Field(ge=0, le=1)
    feasibility: Literal["feasible", "to_verify", "not_feasible"]
    feasibility_detail: str
    usage: Literal["used", "not_used", "unknown"]
    usage_label: str
    reasons: tuple[str, ...]
    neutral_points: tuple[str, ...]
    limitations: tuple[str, ...]
    missing_information: tuple[str, ...]
    supported_objectives: tuple[str, ...]
    resources: tuple[str, ...]
    weekly_minutes_estimate: tuple[int, int]  # (minimum, typical), ShopPilot assumption
    first_action: str


class ChannelsResponse(_Model):
    status: Literal["ok", "error"]
    channels: tuple[ChannelOut, ...] = ()  # Best first, as select_channels ranks them
    priority_limit: int | None = None
    notes: tuple[str, ...] = ()
    error: ServiceError | None = None


# ---------- catalogue ----------

class CatalogueRowInput(_Input):
    """One product of the week. The category is never sent: it comes from the catalogue."""

    product_id: str = Field(min_length=1, max_length=64)
    name: str | None = None
    stock_quantity: int | None = None
    price: float | None = None  # MAD, confirmed by the merchant
    instagram_views: int | None = None
    instagram_likes: int | None = None
    instagram_comments: int | None = None
    instagram_shares: int | None = None


class CatalogueInput(_Input):
    simulation_week: SimulationWeek = SIMULATION_WEEKS[0]
    rows: list[CatalogueRowInput] = Field(max_length=MAX_CATALOGUE_ROWS)


class CatalogueProduct(_Model):
    product_id: str
    name: str  # Saved name, or the technical default "Produit <id>"
    name_is_default: bool
    category: str | None
    stock_quantity: int | None
    price: float | None  # MAD entered by the merchant; never the Olist price
    instagram_views: int | None
    instagram_likes: int | None
    instagram_comments: int | None
    instagram_shares: int | None
    engagement_rate: float | None  # %, calculated by Python; None when not computable
    saved: bool
    issue: str | None = None  # French: the saved row is invalid and was not applied


class CatalogueNotice(_Model):
    simulated_demand: Literal[True] = True
    demand_source: str = ("Simulation historique Olist (Brésil, 2018) : les produits de la "
                          "semaine viennent de cette simulation, pas des ventes de la boutique.")
    currency: Literal["MAD"] = "MAD"


class CatalogueResponse(_Model):
    status: Literal["ok", "error"]
    simulation_week: str | None = None
    products: tuple[CatalogueProduct, ...] = ()  # Products of the week (positive forecast)
    # Saved products with no forecast sale this week: kept, not ranked, not editable here.
    excluded: tuple[CatalogueProduct, ...] = ()
    notice: CatalogueNotice | None = None
    error: ServiceError | None = None
