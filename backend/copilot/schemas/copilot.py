# Marketing Copilot (Partie 2), auteur : roumaissaeeljzr-pixel
# Repris de feature/chatbot (b8861c0), chatbot/backend/app/schemas/copilot.py
# Repris tel quel (seul cet en-tête d'attribution est ajouté).
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from .knowledge import Source


class ConversationCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    title: str | None = Field(default=None, min_length=1, max_length=100)


class Conversation(BaseModel):
    id: UUID
    profile_id: UUID
    title: str | None
    created_at: datetime
    updated_at: datetime


class MessageCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    content: str = Field(min_length=1, max_length=2000)
    response_language: Literal["French", "English"] | None = None


class Message(BaseModel):
    id: int
    role: Literal["user", "assistant"]
    content: str
    created_at: datetime
    sources: list[Source] = Field(default_factory=list)


class ChatTurn(BaseModel):
    conversation: Conversation
    user: Message
    assistant: Message
