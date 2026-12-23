from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, PlainSerializer, field_validator


Currency = Literal[
    "MAD", "USD", "EUR", "GBP", "CAD", "AED", "SAR", "AUD", "CHF", "EGP", "INR", "ZAR"
]
Budget = Annotated[
    Decimal,
    Field(ge=0, max_digits=12, decimal_places=2, allow_inf_nan=False),
    PlainSerializer(float, return_type=float, when_used="json"),
]


class ProfileInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    business_name: str = Field(min_length=1, max_length=120)
    industry: str = Field(min_length=1, max_length=100)
    location: str = Field(min_length=1, max_length=150)
    target_audience: str = Field(min_length=1, max_length=500)
    marketing_objective: str = Field(min_length=1, max_length=250)
    marketing_budget: Budget
    currency: Currency
    preferred_language: str = Field(min_length=1, max_length=60)
    description: str | None = Field(default=None, max_length=500)

    @field_validator("description")
    @classmethod
    def empty_description(cls, value: str | None) -> str | None:
        return value or None


class BusinessProfile(ProfileInput):
    id: UUID
