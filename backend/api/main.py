"""ShopPilot AI — minimal Strategy API.

Run (Windows, from the project folder, after installing requirements-api.txt):
    .\\.venv-fix\\Scripts\\python.exe -m uvicorn api.main:create_app --factory --host 127.0.0.1 --port 8000

Routes: GET /health, POST /api/strategy/analyze, POST /api/strategy/campaign,
GET|PUT /api/business/profile, GET /api/business/options|channels, GET|PUT /api/business/catalogue,
POST /api/auth/register|login|logout, GET /api/auth/me.
Interactive documentation: http://127.0.0.1:8000/docs
With SHOPPILOT_AUTH=1 the business and strategy routes need a session (cookie from /api/auth)
and each user works on their own database; otherwise one configured profile, without login.
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .dependencies import SESSION_COOKIE, NotAuthenticated
from .routes.auth import UNAUTHORIZED, _clear_session
from .routes.auth import router as auth_router
from copilot.api.copilot import CopilotError
from copilot.api.copilot import router as copilot_router

from creative.api import CreativeError
from creative.api.advertisements import router as ads_router
from creative.api.claimguard import router as claim_router
from creative.api.images import router as images_router
from creative.services.ad_reviews import ReviewConflict
from creative.services.image_jobs import ImageJobs
from creative.services.claimguard import close_worker

from .routes.business import router as business_router
from .routes.ml_xai import router as ml_xai_router
from .routes.dashboard import router as dashboard_router
from .routes.strategy import router as strategy_router
from .settings import ROOT, Settings, settings_from_env

LOGGER = logging.getLogger("shoppilot.api")
VERSION = "0.1.0"


def _error(status, code, message, field=None):
    return JSONResponse(status_code=status, content={
        "status": "error", "error": {"code": code, "message": message, "field": field}})


def create_app(settings: Settings | None = None) -> FastAPI:
    if settings is None:
        from dotenv import load_dotenv

        load_dotenv(ROOT / ".env")  # GEMINI_API_KEY stays in the server process
        settings = settings_from_env()
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        try:
            yield
        finally:
            await app.state.image_jobs.close()
            close_worker()

    app = FastAPI(lifespan=lifespan, title="ShopPilot AI — Strategy API", version=VERSION)
    app.state.settings = settings
    app.state.image_jobs = ImageJobs()
    app.add_middleware(CORSMiddleware, allow_origins=list(settings.cors_origins),
                       allow_credentials=False, allow_methods=["GET", "POST", "PUT"],
                       allow_headers=["Content-Type", "Authorization"])

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, error: RequestValidationError):
        first = (error.errors() or [{}])[0]
        location = [str(p) for p in first.get("loc", ()) if p != "body"]
        return _error(422, "invalid_request", "Requête invalide : vérifiez les paramètres.",
                      ".".join(location) or None)

    @app.exception_handler(CreativeError)
    async def creative_error(request: Request, error: CreativeError):
        response = _error(error.status, "creative_error", str(error))
        response.headers.update(error.headers)
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(ReviewConflict)
    async def review_conflict(request: Request, error: ReviewConflict):
        return _error(409, "review_conflict", "Profil absent ou brouillon expiré. Vérifiez Ma boutique et recommencez.")

    @app.exception_handler(CopilotError)
    async def copilot_error(request: Request, error: CopilotError):
        # Marketing Copilot (Partie 2): its errors in the ShopPilot envelope.
        return _error(error.status, error.code, error.message)

    @app.exception_handler(NotAuthenticated)
    async def not_authenticated(request: Request, error: NotAuthenticated):
        response = _error(401, "unauthorized", UNAUTHORIZED)
        response.headers["Cache-Control"] = "no-store"
        if request.cookies.get(SESSION_COOKIE):
            _clear_session(response, request)  # Expired or revoked: remove the stale cookie
        return response

    @app.exception_handler(Exception)
    async def unexpected(request: Request, error: Exception):
        LOGGER.exception("Erreur inattendue de l'API")  # Details in the server log only
        return _error(500, "internal_error", "Erreur interne du service.")

    @app.get("/health")
    def health():
        return {
            "status": "ok", "service": "shoppilot-strategy", "version": VERSION,
            "database": "available" if settings.db_path.exists() else "missing",
            "mode": "demo" if settings.demo else "main",
            "llm": "configured" if settings.llm_configured else "not_configured",
            "authentication": "enabled" if settings.auth_enabled else "disabled",
        }

    app.include_router(ads_router)
    app.include_router(claim_router)
    app.include_router(images_router)
    app.include_router(strategy_router)
    app.include_router(business_router)
    app.include_router(ml_xai_router)
    app.include_router(auth_router)
    app.include_router(copilot_router)  # Marketing Copilot (Partie 2, feature/chatbot)
    app.include_router(dashboard_router)  # Vue d'ensemble, lecture seule
    return app

