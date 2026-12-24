from . import CreativeError
from typing import Annotated
from fastapi import APIRouter, Depends, Request, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from api.dependencies import ShopContext, shop_context
from ..schemas.advertisements import Approval, Brief, Draft, Review, Revision
from ..services.ad_reviews import EvidenceRequired, shop_profile
from ..services.claimguard import ClaimGuardUnavailable
from ..services.advertisements import InvalidProduct, generate_ads
from ..services.ollama import OllamaChat, OllamaError, OllamaSettings

Shop = Annotated[ShopContext, Depends(shop_context)]

router = APIRouter(prefix="/api/creative/ads", tags=["Creative Studio"])


@router.post("/generate")
def generate(shop: Shop, brief: Brief, request: Request,
             response: Response) -> list[Draft]:
    profile = shop_profile(shop)
    response.headers["Cache-Control"] = "no-store"
    try:
        ads = generate_ads(profile, brief, OllamaChat(OllamaSettings.from_environment()))
        return request.app.state.image_jobs.reviews.register(shop, profile, brief, ads)
    except InvalidProduct as exc:
        raise CreativeError(422, "Enter a product name without prices or offers.") from exc
    except OllamaError as exc:
        raise CreativeError(exc.status, str(exc)) from exc


def review_token(response: Response, auth: Annotated[HTTPAuthorizationCredentials, Depends(HTTPBearer())]):
    response.headers["Cache-Control"] = "no-store"
    return auth.credentials


Token = Annotated[str, Depends(review_token)]


@router.post("/invalidate")
def invalidate(shop: Shop, body: Revision, request: Request, token: Token):
    request.app.state.image_jobs.reviews.invalidate(shop, body, token)
    return {"invalidated": True}


@router.post("/recheck")
def recheck(shop: Shop, body: Review, request: Request, token: Token):
    try:
        return request.app.state.image_jobs.reviews.recheck(shop, body, token)
    except ClaimGuardUnavailable as exc:
        raise CreativeError(503, "ClaimGuard unavailable. Retry before approval.") from exc


@router.post("/approve")
def approve(shop: Shop, body: Approval, request: Request, token: Token):
    try:
        grant = request.app.state.image_jobs.reviews.approve(shop, body, token)
    except EvidenceRequired as exc:
        raise CreativeError(422, "Confirm supporting evidence for this revision.") from exc
    return {"approval_token": grant}
