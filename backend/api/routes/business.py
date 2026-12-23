"""Business Management routes (Part 1): thin HTTP wrappers over strategy.business_service.

The profile and the database are chosen by the server (api.dependencies.shop_context): the
configured profile, or the connected user's own database when authentication is enabled.
GET /options stays public: it only returns the static choices of the form.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Body, Depends, Query, Request
from fastapi.responses import JSONResponse

from api.auth.schemas import UNAUTHORIZED_DOC
from api.dependencies import ShopContext, shop_context
from strategy.business_schemas import (
    CatalogueInput, CatalogueResponse, ChannelsResponse, OptionsResponse, ProfileInput,
    ProfileResponse,
)
from strategy.business_service import (
    business_options, get_business_catalogue, get_business_channels, get_business_profile,
    save_business_catalogue, save_business_profile,
)
from strategy.schemas import HTTP_STATUS, SIMULATION_WEEKS, SimulationWeek

router = APIRouter(prefix="/api/business", tags=["business"])


def _respond(response) -> JSONResponse:
    status = 200 if response.status == "ok" else HTTP_STATUS[response.error.code]
    return JSONResponse(status_code=status, content=response.model_dump(mode="json"))


def _responses(model, codes):
    return {**{code: {"model": model, "description": text} for code, text in codes.items()},
            **UNAUTHORIZED_DOC}


Shop = Annotated[ShopContext, Depends(shop_context)]


_INVALID = "invalid_request (champ inconnu, type invalide, JSON mal formé) ou invalid_input " \
           "(valeur refusée : message en français et champ à corriger dans error.field)."
_SIMULATION = "simulation_unavailable : la simulation Olist ou le modèle n'a pas pu s'exécuter."

_PROFILE_EXAMPLE = {"default": {"summary": "Profil complet", "value": {
    "business_name": "Boutique Amal", "city": "Berkane", "business_type": "fashion",
    "sector": None, "description": None, "preferred_language": "fr",
    "objectives": ["increase_sales", "clear_stock"],
    "objective_weights": {"increase_sales": 8, "clear_stock": 5},
    "budget_mad": 0, "available_minutes": 120, "available_channels": ["instagram", "whatsapp"],
    "target_customers": None, "target_customers_basis": "assumption",
    "has_physical_store": True, "has_customer_contacts": None}}}
_CATALOGUE_EXAMPLE = {"default": {
    "summary": "Aucune ligne (rien n'est écrit)",
    "description": ("Remplacez rows par les produits renvoyés par GET /api/business/catalogue "
                    "pour la même semaine ; une ligne invalide bloque tout l'enregistrement."),
    "value": {"simulation_week": "2018-06-16", "rows": []}}}


@router.get("/options", response_model=OptionsResponse)
def options():
    return _respond(business_options())


@router.get("/profile", response_model=ProfileResponse, responses=_responses(
    ProfileResponse, {500: "internal_error : le profil n'a pas pu être lu."}))
def read_profile(shop: Shop):
    return _respond(get_business_profile(db_path=shop.db_path, profile_id=shop.profile_id))


@router.put("/profile", response_model=ProfileResponse, responses=_responses(
    ProfileResponse, {422: _INVALID, 500: "internal_error : le profil n'a pas pu être enregistré."}))
def write_profile(profile: Annotated[ProfileInput, Body(openapi_examples=_PROFILE_EXAMPLE)],
                  shop: Shop):
    return _respond(save_business_profile(profile, db_path=shop.db_path,
                                          profile_id=shop.profile_id))


@router.get("/channels", response_model=ChannelsResponse, responses=_responses(
    ChannelsResponse, {404: "data_not_found : aucune base de données pour cette boutique.",
                       409: "profile_missing ou profile_invalid : aucun profil enregistré utilisable."}))
def read_channels(shop: Shop):
    return _respond(get_business_channels(db_path=shop.db_path, profile_id=shop.profile_id))


@router.get("/catalogue", response_model=CatalogueResponse, responses=_responses(
    CatalogueResponse, {422: "invalid_request : semaine de simulation inconnue.", 503: _SIMULATION}))
def read_catalogue(request: Request, shop: Shop,
                   simulation_week: Annotated[SimulationWeek, Query()] = SIMULATION_WEEKS[0]):
    settings = request.app.state.settings
    return _respond(get_business_catalogue(simulation_week, db_path=shop.db_path,
                                           simulate=settings.simulate))


@router.put("/catalogue", response_model=CatalogueResponse, responses=_responses(
    CatalogueResponse, {422: _INVALID, 503: _SIMULATION,
                        500: "internal_error : le catalogue n'a pas pu être enregistré."}))
def write_catalogue(catalogue: Annotated[CatalogueInput, Body(openapi_examples=_CATALOGUE_EXAMPLE)],
                    request: Request, shop: Shop):
    settings = request.app.state.settings
    return _respond(save_business_catalogue(catalogue, db_path=shop.db_path,
                                            simulate=settings.simulate))
