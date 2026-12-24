"""Strategy routes: thin HTTP wrappers over strategy.service (no logic duplicated)."""

from __future__ import annotations

from contextlib import contextmanager
from typing import Annotated

from fastapi import APIRouter, Body, Depends, Request
from fastapi.responses import JSONResponse

from api.auth.schemas import UNAUTHORIZED_DOC
from api.dependencies import ShopContext, shop_context
from strategy import llm_config
from strategy.schemas import (
    HTTP_STATUS, AnalyzeOptions, AnalyzeRequest, AnalyzeResponse, CampaignOptions,
    CampaignRequest, CampaignResponse,
)
from strategy.service import analyze_business, generate_campaign

router = APIRouter(prefix="/api/strategy", tags=["strategy"])


@contextmanager
def _gemini(settings):
    client = settings.gemini_client_factory() if settings.gemini_client_factory else None
    try:
        yield client
    finally:
        close = getattr(client, "close", None)
        if callable(close):
            close()


def _respond(response) -> JSONResponse:
    status = 200 if response.status == "ok" else HTTP_STATUS[response.error.code]
    return JSONResponse(status_code=status, content=response.model_dump(mode="json"))


_ERRORS = {
    404: "data_not_found : aucune base de données pour cette boutique.",
    422: "invalid_request (champ inconnu ou invalide, JSON mal formé) ou invalid_input.",
    503: "simulation_unavailable : la simulation Olist ou le modèle n'a pas pu s'exécuter.",
}
_ANALYZE_EXAMPLES = {
    "default": {"summary": "Analyse déterministe seule",
                "value": {"simulation_week": "2018-06-16", "include_insights": False}},
    "insights": {"summary": "Avec les explications de l'IA (1 appel)",
                 "value": {"simulation_week": "2018-06-16", "include_insights": True}},
}
_CAMPAIGN_EXAMPLES = {
    "default": {"summary": "Sans contrôle de cohérence",
                "description": "La campagne suit l'analyse calculée au moment de l'appel.",
                "value": {"simulation_week": "2018-06-16", "use_insights": False,
                          "max_attempts": 1}},
    "checked": {"summary": "Avec le report_id de l'analyse",
                "description": ("Remplacez la valeur par report.report_id renvoyé par "
                                "/api/strategy/analyze appelé avec la même semaine et la même "
                                "langue. S'il ne correspond plus : 409 report_outdated."),
                "value": {"simulation_week": "2018-06-16",
                          "expected_report_id": "<report.report_id de /api/strategy/analyze>",
                          "use_insights": False, "max_attempts": 1}},
}


def _responses(model, conflict):
    return {**{code: {"model": model, "description": text}
               for code, text in {**_ERRORS, 409: conflict}.items()}, **UNAUTHORIZED_DOC}


Shop = Annotated[ShopContext, Depends(shop_context)]


@router.post("/analyze", response_model=AnalyzeResponse, responses=_responses(
    AnalyzeResponse, "profile_missing ou profile_invalid : aucun profil enregistré utilisable."))
def analyze(options: Annotated[AnalyzeOptions, Body(openapi_examples=_ANALYZE_EXAMPLES)],
            request: Request, shop: Shop):
    settings = request.app.state.settings
    service_request = AnalyzeRequest(profile_id=shop.profile_id, **options.model_dump())
    with _gemini(settings) if options.include_insights else _none() as client:
        response = analyze_business(
            service_request, db_path=shop.db_path, simulate=settings.simulate,
            insights_provider=(llm_config.insights_provider(client)
                               if settings.llm_configured else None))
    return _respond(response)


@router.post("/campaign", response_model=CampaignResponse, responses=_responses(
    CampaignResponse,
    "report_outdated : expected_report_id ne correspond pas à l'analyse actuelle (données "
    "modifiées, ou semaine ou langue différentes) ; la réponse contient le report_id actuel. "
    "Ou profile_missing / profile_invalid."))
def campaign(options: Annotated[CampaignOptions, Body(openapi_examples=_CAMPAIGN_EXAMPLES)],
             request: Request, shop: Shop):
    settings = request.app.state.settings
    service_request = CampaignRequest(profile_id=shop.profile_id, **options.model_dump())
    with _gemini(settings) as client:
        response = generate_campaign(
            service_request, db_path=shop.db_path, simulate=settings.simulate,
            gemini_client=client,
            insights_provider=(llm_config.insights_provider(client)
                               if settings.llm_configured else None))
    return _respond(response)


@contextmanager
def _none():
    yield None
