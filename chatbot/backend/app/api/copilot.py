from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status

from ..schemas.copilot import ChatTurn, Conversation, ConversationCreate, Message, MessageCreate
from ..services.copilot import CopilotService, ConversationChanged, ConversationNotFound
from ..services.ollama import OllamaChat, OllamaError, OllamaSettings
from .business import Profiles, require_profile


router = APIRouter(
    prefix="/api/copilot/profiles/{profile_id}/conversations", tags=["Marketing Copilot"]
)


def get_copilot(profile_id: UUID, request: Request, profiles: Profiles) -> CopilotService:
    profile = require_profile(profiles.get(profile_id))
    return CopilotService(request.app.state.database_path, profile)


Copilot = Annotated[CopilotService, Depends(get_copilot)]


@router.post("", status_code=status.HTTP_201_CREATED)
def create_conversation(body: ConversationCreate, copilot: Copilot) -> Conversation:
    return copilot.create(body.title)


@router.get("")
def list_conversations(copilot: Copilot) -> list[Conversation]:
    return copilot.conversations()


@router.get("/{conversation_id}/messages")
def get_messages(conversation_id: UUID, copilot: Copilot) -> list[Message]:
    try:
        return copilot.history(conversation_id)
    except ConversationNotFound as exc:
        raise HTTPException(404, "Conversation not found for this business.") from exc


@router.post("/{conversation_id}/messages", status_code=status.HTTP_201_CREATED)
def send_message(conversation_id: UUID, body: MessageCreate, copilot: Copilot) -> ChatTurn:
    try:
        ollama = OllamaChat(OllamaSettings.from_environment())
        return copilot.send(conversation_id, body.content, ollama, body.response_language)
    except ConversationNotFound as exc:
        raise HTTPException(404, "Conversation not found for this business.") from exc
    except ConversationChanged as exc:
        raise HTTPException(409, "This conversation changed. Refresh the chat before retrying.") from exc
    except OllamaError as exc:
        raise HTTPException(exc.status, str(exc)) from exc
