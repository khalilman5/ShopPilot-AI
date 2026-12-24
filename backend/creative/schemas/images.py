from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field
from .advertisements import Review


class ImageRequest(Review):
    seed: int | None = Field(default=None, strict=True, ge=0, le=2**53 - 1)


class ImageTicket(BaseModel):
    job_id: UUID
    access_token: str
    status: Literal["queued"] = "queued"


class ImageStatus(BaseModel):
    job_id: UUID
    status: Literal["queued", "running", "ready", "failed"]
    seed: int | None = None
    error: str | None = None
    error_status: int | None = None
