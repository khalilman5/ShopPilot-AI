"""Headless Strategy Agent pipeline (J4a).

`run_strategy()` only chains existing modules; it holds no business rule of
its own:

    rank_products → select_channels → build_context → build_diagnosis
    → build_measurement_plan → build_campaign_brief (v1.0)

It receives data that is already loaded and performs no I/O: no Streamlit, no
SQLite, no Gemini call and no Olist simulation call. A campaign, if any, was
generated and validated beforehand (test_gemini.generer_campagne) and is only
attached to the product it was generated for.

The product presented is the same as in the application: the recommended
product, otherwise the first ranked product (follow-up when everything is out
of stock).
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from typing import Any, Literal, Mapping

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .brief import CampaignBrief, CampaignLike, build_campaign_brief
from .channels import ChannelSelectionResult, select_channels
from .context import MISSING_REASONS, REASON_FIELDS, StrategyContext, build_context
from .diagnosis import Diagnosis, build_diagnosis
from .models import BusinessProfile, ProductCandidate, StrategyResult
from .planning import MeasurementPlan, build_measurement_plan
from .scoring import rank_products

REPORT_VERSION = "1.0"


class StrategyInputError(ValueError):
    """Invalid pipeline input; `field` names the input to correct."""

    def __init__(self, field_name: str, message: str) -> None:
        super().__init__(f"{field_name}: {message}")
        self.field = field_name


@dataclass(frozen=True)
class StrategyRequest:
    profile: BusinessProfile
    candidates: tuple[ProductCandidate, ...]
    simulation_week: str
    # Historical Olist prices (reais) by product id, as in the application. A
    # product absent from this mapping has no confirmable MAD price.
    historical_prices: Mapping[str, float | None] = field(default_factory=dict)
    language: Literal["fr", "ary"] | None = None  # None = the profile's language
    campaign: CampaignLike | None = None
    campaign_product_id: str | None = None
    generated_at: datetime | None = None
    # Why a value is missing, by product id and field (stock, price, engagement):
    # "not_provided" (default), "unavailable" or "invalid". Annotations only: the
    # scores never depend on them.
    data_status: Mapping[str, Mapping[str, str]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not isinstance(self.profile, BusinessProfile):
            raise StrategyInputError("profile", "must be a BusinessProfile")
        if not isinstance(self.candidates, (tuple, list)):
            raise StrategyInputError("candidates", "must be a list of ProductCandidate")
        object.__setattr__(self, "candidates", tuple(self.candidates))
        if any(not isinstance(c, ProductCandidate) for c in self.candidates):
            raise StrategyInputError("candidates", "must only contain ProductCandidate")
        ids = [c.product_id for c in self.candidates]
        if len(ids) != len(set(ids)):
            raise StrategyInputError("candidates", "contain the same product_id twice")
        if not isinstance(self.simulation_week, str):
            raise StrategyInputError("simulation_week", "must be a YYYY-MM-DD date")
        try:
            date.fromisoformat(self.simulation_week)
        except ValueError:
            raise StrategyInputError("simulation_week", "must be a YYYY-MM-DD date") from None
        if not isinstance(self.historical_prices, Mapping):
            raise StrategyInputError("historical_prices", "must be a mapping")
        object.__setattr__(self, "historical_prices", dict(self.historical_prices))
        if not isinstance(self.data_status, Mapping) or any(
                not isinstance(fields, Mapping)
                or any(f not in REASON_FIELDS or r not in MISSING_REASONS
                       for f, r in fields.items())
                for fields in self.data_status.values()):
            raise StrategyInputError("data_status", "must map product ids to field reasons")
        object.__setattr__(self, "data_status",
                           {pid: dict(fields) for pid, fields in self.data_status.items()})
        if self.language not in (None, "fr", "ary"):
            raise StrategyInputError("language", "must be fr or ary")
        if self.generated_at is not None and (
                not isinstance(self.generated_at, datetime) or self.generated_at.tzinfo is None):
            raise StrategyInputError("generated_at", "must be a datetime with a time zone")
        if (self.campaign is None) != (self.campaign_product_id is None):
            raise StrategyInputError(
                "campaign_product_id", "is required with a campaign, and only with a campaign")
        if self.campaign is not None:
            for attribute in ("plan", "legende_reel", "texte_story"):
                if not hasattr(self.campaign, attribute):
                    raise StrategyInputError("campaign", f"has no {attribute}")


def promotion_status(selected_product_id: str | None, product_count: int) -> str:
    """Explicit promotion state; Python decides, from stock eligibility only."""
    if product_count == 0:
        return "no_products"
    return "no_eligible_product" if selected_product_id is None else "eligible_product"


class StrategyReport(BaseModel):
    """JSON output of a pipeline run, for an API or another module."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    report_version: Literal["1.0"]
    report_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    generated_at: str
    simulation_week: str
    language: Literal["fr", "ary"]
    selected_product_id: str | None  # Recommended product (eligible), if any
    presented_product_id: str | None  # Product the brief describes
    # eligible_product: a product can be promoted (selected_product_id);
    # no_eligible_product: every product is out of stock, no promotion (the presented
    # product is only followed up); no_products: nothing was analysed.
    promotion_status: Literal["eligible_product", "no_eligible_product", "no_products"]
    context: StrategyContext
    diagnosis: Diagnosis
    plan: MeasurementPlan
    brief: CampaignBrief | None  # None only when there is no product at all

    @model_validator(mode="after")
    def _consistency(self) -> "StrategyReport":
        datetime.fromisoformat(self.generated_at)
        if self.diagnosis.selected_product_id != self.selected_product_id:
            raise ValueError("selected_product_id differs from the diagnosis")
        if self.promotion_status != promotion_status(self.selected_product_id,
                                                     len(self.diagnosis.products)):
            raise ValueError("promotion_status contradicts the diagnosis")
        if (self.brief is None) != (self.presented_product_id is None):
            raise ValueError("a brief exists exactly when a product is presented")
        if self.brief is not None and self.brief.product.product_id != self.presented_product_id:
            raise ValueError("the brief describes another product")
        if self.report_id != compute_report_id(self):
            raise ValueError("report_id does not match the report's content")
        return self

    def to_json(self, **options: Any) -> str:
        return self.model_dump_json(**options)

    @classmethod
    def from_json(cls, data: str | bytes) -> "StrategyReport":
        return cls.model_validate_json(data)


def compute_report_id(report: StrategyReport | dict) -> str:
    """SHA256 of the report's content, without its identifier and creation times."""
    data = report.model_dump(mode="json") if isinstance(report, BaseModel) else dict(report)
    data.pop("report_id", None)
    data.pop("generated_at", None)
    if isinstance(data.get("brief"), dict):
        data["brief"] = {k: v for k, v in data["brief"].items() if k != "generated_at"}
    canonical = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class StrategyRun:
    """Python objects of a run, for in-process use (Streamlit, tests)."""

    request: StrategyRequest
    result: StrategyResult
    channels: ChannelSelectionResult
    context: StrategyContext
    diagnosis: Diagnosis
    plan: MeasurementPlan
    brief: CampaignBrief | None
    presented_product_id: str | None
    language: Literal["fr", "ary"]
    generated_at: datetime

    def report(self) -> StrategyReport:
        data = dict(
            report_version=REPORT_VERSION,
            generated_at=self.generated_at.isoformat(),
            simulation_week=self.request.simulation_week,
            language=self.language,
            selected_product_id=self.diagnosis.selected_product_id,
            presented_product_id=self.presented_product_id,
            promotion_status=promotion_status(self.diagnosis.selected_product_id,
                                              len(self.diagnosis.products)),
            context=self.context, diagnosis=self.diagnosis, plan=self.plan, brief=self.brief,
        )
        dumped = {k: v.model_dump(mode="json") if isinstance(v, BaseModel) else v
                  for k, v in data.items()}
        return StrategyReport.model_validate({**data, "report_id": compute_report_id(dumped)})


def run_strategy(request: StrategyRequest) -> StrategyRun:
    """Chain the existing Strategy Agent modules on already-loaded data."""
    if not isinstance(request, StrategyRequest):
        raise StrategyInputError("request", "must be a StrategyRequest")
    profile = request.profile
    created = request.generated_at or datetime.now(timezone.utc)
    language = request.language or profile.preferred_language

    result = rank_products(request.candidates, profile)
    channels = select_channels(profile)
    context = build_context(profile, request.candidates, data_status=request.data_status,
                            simulation_week=request.simulation_week,
                            historical_prices=request.historical_prices)
    diagnosis = build_diagnosis(context, result, channels)
    plan = build_measurement_plan(context, result, channels)

    presented = result.recommended_product or (result.ranked_products[0]
                                                if result.ranked_products else None)
    if request.campaign is not None:
        if presented is None:
            raise StrategyInputError("campaign", "cannot be attached: there is no product")
        if request.campaign_product_id != presented.product_id:
            raise StrategyInputError(
                "campaign_product_id",
                "the campaign was generated for another product than the one presented")
    brief = None
    if presented is not None:
        candidate = next(c for c in request.candidates if c.product_id == presented.product_id)
        price_id = f"product.{presented.product_id}.price"
        price_mad = context.get(price_id).value if context.has(price_id) else None
        brief = build_campaign_brief(
            profile=profile, strategy=result, product_score=presented, candidate=candidate,
            channels=channels, simulation_week=request.simulation_week, language=language,
            price_mad=price_mad, campaign=request.campaign, generated_at=created,
        )
    return StrategyRun(
        request=request, result=result, channels=channels, context=context,
        diagnosis=diagnosis, plan=plan, brief=brief,
        presented_product_id=None if presented is None else presented.product_id,
        language=language, generated_at=created,
    )


def run_strategy_report(request: StrategyRequest) -> StrategyReport:
    """Convenience for an API: run the pipeline and return its JSON report."""
    return run_strategy(request).report()


__all__ = [
    "StrategyInputError", "StrategyReport", "StrategyRequest", "StrategyRun",
    "compute_report_id", "run_strategy", "run_strategy_report",
]
