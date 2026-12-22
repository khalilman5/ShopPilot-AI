"""Request, response and error schemas of the Strategy Agent service.

These are the contracts a future FastAPI layer can expose as is (Pydantic v2,
JSON-serializable with model_dump(mode="json") / model_dump_json()).
See docs/STRATEGY_API.md.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .campaign_service import StrategyCampaign
from .insights import InsightsOutcome
from .pipeline import StrategyReport

SIMULATION_WEEKS = ("2018-06-16", "2018-06-23")  # Weeks available in the Olist simulation
SimulationWeek = Literal["2018-06-16", "2018-06-23"]
REPORT_ID_PATTERN = r"^[0-9a-f]{64}$"  # sha256 of the report content

ErrorCode = Literal[
    "invalid_request",      # 422: request fields
    "data_not_found",       # 404: no business database
    "profile_missing",      # 409: no saved business profile
    "profile_invalid",      # 409: saved profile cannot be used
    "simulation_unavailable",  # 503: Olist simulation / model could not run
    "invalid_input",        # 422: data refused by the strategy pipeline
    "report_outdated",      # 409: data changed since the report the client holds
    "internal_error",       # 500
]

HTTP_STATUS = {
    "invalid_request": 422, "invalid_input": 422, "data_not_found": 404,
    "profile_missing": 409, "profile_invalid": 409, "report_outdated": 409,
    "simulation_unavailable": 503, "internal_error": 500,
}


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class ServiceError(_Model):
    code: ErrorCode
    message: str  # French, for the merchant; never raw exception text
    field: str | None = None


class AnalyzeOptions(_Model):
    """What an API client may send (the profile is chosen by the server)."""

    simulation_week: SimulationWeek = SIMULATION_WEEKS[0]
    language: Literal["fr", "ary"] | None = None  # None: the profile's language
    include_insights: bool = False  # One LLM call when True and a provider is configured



class AnalyzeRequest(AnalyzeOptions):
    profile_id: str = Field(default="default", min_length=1, max_length=64)


class DataNotice(_Model):
    simulated_demand: Literal[True] = True
    demand_source: str = ("Simulation historique Olist (Brésil, 2018) : ce ne sont pas les "
                          "ventes de la boutique.")
    actual_sales: Literal["not_recorded"] = "not_recorded"
    ignored_rows: tuple[str, ...] = ()  # Saved catalogue rows ignored as invalid


class AnalyzeResponse(_Model):
    status: Literal["ok", "error"]
    report: StrategyReport | None = None  # Deterministic result (always, when ok)
    insights: InsightsOutcome | None = None  # LLM explanations, validated, or why not
    data: DataNotice | None = None
    error: ServiceError | None = None


class CampaignOptions(_Model):
    """What an API client may send (the profile is chosen by the server)."""

    simulation_week: SimulationWeek = SIMULATION_WEEKS[0]
    language: Literal["fr", "ary"] | None = None
    expected_report_id: str | None = Field(
        default=None, pattern=REPORT_ID_PATTERN,
        description=("Optional consistency check: report.report_id returned by POST "
                     "/api/strategy/analyze called with the same simulation_week and "
                     "language (64 lowercase hex characters). Omit it to skip the check."))
    use_insights: bool = False  # Adds one LLM call before the campaign call
    max_attempts: int = Field(default=1, ge=1, le=2)



class CampaignRequest(CampaignOptions):
    profile_id: str = Field(default="default", min_length=1, max_length=64)


class CampaignResponse(_Model):
    status: Literal["ok", "error"]
    report_id: str | None = None
    campaign: StrategyCampaign | None = None  # status inside: generated / rejected / ...
    insights: InsightsOutcome | None = None
    error: ServiceError | None = None
