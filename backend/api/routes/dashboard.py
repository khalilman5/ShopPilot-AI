"""Dashboard route: a thin, read-only wrapper over strategy.dashboard_service.

The shop is the one chosen by the server (api.dependencies.shop_context): the connected user's
own database when authentication is enabled, the configured profile otherwise.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from api.auth.schemas import UNAUTHORIZED_DOC
from api.dependencies import ShopContext, shop_context
from strategy.dashboard_service import DashboardResponse, get_dashboard_summary
from strategy.schemas import HTTP_STATUS

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])


@router.get("/summary", response_model=DashboardResponse, responses={
    500: {"model": DashboardResponse, "description": "internal_error : lecture impossible."},
    **UNAUTHORIZED_DOC})
def summary(request: Request, shop: Annotated[ShopContext, Depends(shop_context)]):
    response = get_dashboard_summary(db_path=shop.db_path, profile_id=shop.profile_id,
                                     llm_configured=request.app.state.settings.llm_configured)
    status = 200 if response.status == "ok" else HTTP_STATUS[response.error.code]
    return JSONResponse(status_code=status, content=response.model_dump(mode="json"))
