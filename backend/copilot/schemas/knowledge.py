# Marketing Copilot (Partie 2), auteur : roumaissaeeljzr-pixel
# Repris de feature/chatbot (b8861c0), chatbot/backend/app/schemas/knowledge.py
# Repris tel quel (seul cet en-tête d'attribution est ajouté).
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
