from typing import Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from .claimguard import ClaimGuardResponse


class Brief(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    product: str = Field(min_length=1, max_length=160)
    language: Literal["French", "English", "both"]
    count: int = Field(default=3, ge=1, le=5)
    channel: Literal["Instagram", "Facebook", "LinkedIn", "Google Ads"]
    tone: Literal["friendly", "professional", "playful"]
    notes: str = Field(default="", max_length=400)


class Copy(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    title: str = Field(min_length=1, max_length=120)
    body: str = Field(min_length=1, max_length=550)
    cta: str = Field(min_length=1, max_length=100)

    def text(self):
        return "\n".join((self.title, self.body, self.cta))


class GeneratedCopy(Copy):
    """Qwen output plus a planning label used to enforce distinct creative angles."""
    title: str = Field(min_length=1, max_length=120)
    body: str = Field(min_length=1, max_length=550)
    cta: str = Field(min_length=1, max_length=100)
    angle: Literal["emotional", "customer_benefit", "lifestyle", "elegance", "discovery"]


class Variants(BaseModel):
    """One model call fills exactly one angle of the requested brief."""
    model_config = ConfigDict(extra="forbid")
    ads: list[GeneratedCopy] = Field(min_length=1, max_length=1)


class Ad(Copy):
    reformulated: bool = False
    quality_warning: str | None = None
    origin: Literal["generated", "template"]
    source_model: str | None = None
    language: Literal["French", "English"]
    analysis: ClaimGuardResponse | None


class Draft(Ad):
    ad_id: UUID
    version: UUID
    review_token: str = Field(repr=False)


class Revision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ad_id: UUID
    version: UUID


class Review(Revision):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=10000)
    brief: Brief
    title: str = Field(min_length=1, max_length=120)
    body: str = Field(min_length=1, max_length=550)
    cta: str = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def valid_copy(self):
        if any(part != part.strip() for part in (self.title, self.body, self.cta)):
            raise ValueError("Copy fields cannot start or end with whitespace.")
        if self.text != "\n".join((self.title, self.body, self.cta)):
            raise ValueError("The reviewed text must match the title, message and CTA.")
        return self

    @field_validator("text")
    @classmethod
    def exact_text(cls, value: str) -> str:
        if not value.strip() or "\x00" in value:
            raise ValueError("Invalid draft")
        return value


class Approval(Review):
    # Explicit attestation for this analysis only. Never accepted on image requests.
    evidence_confirmed_for: UUID | None = None
