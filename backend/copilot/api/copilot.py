# Marketing Copilot (Partie 2), auteur : roumaissaeeljzr-pixel
# Repris de feature/chatbot (b8861c0), chatbot/backend/app/api/copilot.py
# Adapté : routes sans profile_id dans l'URL ; l'utilisateur vient de la session ShopPilot
# (api.dependencies.shop_context) et le profil de Ma boutique ; erreurs au format ShopPilot.
# Les quatre routes et leur comportement sont ceux d'origine.
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, status

from api.dependencies import ShopContext, shop_context
from strategy.business_service import get_business_profile

from ..database.sqlite import initialize
from ..schemas.copilot import ChatTurn, Conversation, ConversationCreate, Message, MessageCreate
from ..schemas.shop_context import copilot_profile, saved_catalogue
from ..services.copilot import CopilotService, ConversationChanged, ConversationNotFound
from ..services.ollama import OllamaChat, OllamaError, OllamaSettings


class CopilotError(Exception):
    """Réponse d'erreur du Copilot dans l'enveloppe ShopPilot (voir api.main)."""

    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


router = APIRouter(prefix="/api/copilot/conversations", tags=["Marketing Copilot"])

NO_PROFILE = "Enregistrez d'abord le profil de votre boutique dans Ma boutique."


def get_copilot(shop: Annotated[ShopContext, Depends(shop_context)]) -> CopilotService:
    response = get_business_profile(db_path=shop.db_path, profile_id=shop.profile_id)
    if response.status != "ok" or response.state != "saved" or response.profile is None:
        raise CopilotError(409, "profile_missing", NO_PROFILE)
    initialize(shop.db_path)  # Tables du Copilot, créées si besoin dans la base de l'utilisateur
    # Catalogue : uniquement les produits enregistrés dans la base de ce compte (product_inventory).
    profile = copilot_profile(response.profile.model_dump(), shop.profile_id, saved_catalogue(shop.db_path))
    return CopilotService(shop.db_path, profile)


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
        raise CopilotError(404, "conversation_not_found", "Conversation not found for this business.") from exc


@router.post("/{conversation_id}/messages", status_code=status.HTTP_201_CREATED)
def send_message(conversation_id: UUID, body: MessageCreate, copilot: Copilot) -> ChatTurn:
    try:
        ollama = OllamaChat(OllamaSettings.from_environment())
        return copilot.send(conversation_id, body.content, ollama, body.response_language)
    except ConversationNotFound as exc:
        raise CopilotError(404, "conversation_not_found", "Conversation not found for this business.") from exc
    except ConversationChanged as exc:
        raise CopilotError(409, "conversation_changed",
                           "This conversation changed. Refresh the chat before retrying.") from exc
    except OllamaError as exc:
        raise CopilotError(exc.status, "ollama_error", str(exc)) from exc
