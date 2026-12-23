from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel


class Document(BaseModel):
    id: UUID
    name: str
    scope: Literal["shared", "private"]
    status: Literal["indexing", "ready", "failed"]
    error: str | None
    created_at: datetime
    chunks: int


class Source(BaseModel):
    document_id: UUID
    name: str
    scope: Literal["shared", "private"]
    page: int | None
    chunk_id: int


class Passage(Source):
    text: str
    score: float
