from . import CreativeError
from api.dependencies import shop_context
from fastapi import Depends, APIRouter

from ..schemas.claimguard import ClaimGuardRequest, ClaimGuardResponse
from ..services.claimguard import ClaimGuardUnavailable, analyze_text

router = APIRouter(dependencies=[Depends(shop_context)], prefix="/api/creative/claimguard", tags=["ClaimGuard"])


@router.post("/analyze", response_model=ClaimGuardResponse)
def analyze(request: ClaimGuardRequest):
    if not request.text.strip():
        raise CreativeError(422, "Empty advertising text.")
    try:
        return analyze_text(request.text)
    except ClaimGuardUnavailable as exc:
        raise CreativeError(503, "ClaimGuard unavailable; manual review required.") from exc
