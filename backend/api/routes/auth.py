"""Account routes: register, login, logout and current user (session in an HttpOnly cookie).

With Settings.auth_enabled, the same session selects the user's shop (api.dependencies).
"""

from __future__ import annotations

import logging
from typing import Annotated

from fastapi import APIRouter, Body, Request
from fastapi.responses import JSONResponse

from api.auth.passwords import InvalidPassword
from api.auth.schemas import AUTH_HTTP_STATUS, AuthError, AuthResponse, AuthUser, LoginInput, RegisterInput
from api.auth.storage import SESSION_TTL, AuthStore, EmailTaken, InvalidUserData, User
from api.dependencies import SESSION_COOKIE

LOGGER = logging.getLogger("shoppilot.api.auth")
router = APIRouter(prefix="/api/auth", tags=["auth"])

COOKIE_NAME = SESSION_COOKIE
INVALID_CREDENTIALS = "Email ou mot de passe incorrect."
UNAUTHORIZED = "Vous n'êtes pas connecté."


def _store(request: Request) -> AuthStore:
    return AuthStore(request.app.state.settings.auth_db_path)


def _cookie_options(request: Request) -> dict:
    return {"path": "/", "httponly": True, "samesite": "lax",
            "secure": request.app.state.settings.cookie_secure}


def _json(status: int, body: AuthResponse) -> JSONResponse:
    response = JSONResponse(status_code=status, content=body.model_dump(mode="json"))
    response.headers["Cache-Control"] = "no-store"
    return response


def _ok(user: User, status: int = 200) -> JSONResponse:
    return _json(status, AuthResponse(status="ok", user=AuthUser(id=user.id, name=user.name, email=user.email)))


def _error(code: str, message: str, field: str | None = None) -> JSONResponse:
    return _json(AUTH_HTTP_STATUS[code], AuthResponse(status="error", error=AuthError(code=code, message=message, field=field)))


def _set_session(response: JSONResponse, request: Request, token: str) -> None:
    seconds = int(SESSION_TTL.total_seconds())
    response.set_cookie(COOKIE_NAME, token, max_age=seconds, expires=seconds, **_cookie_options(request))


def _clear_session(response: JSONResponse, request: Request) -> None:
    response.delete_cookie(COOKIE_NAME, **_cookie_options(request))


def _open_session(request: Request, store: AuthStore, user: User, status: int) -> JSONResponse:
    previous = request.cookies.get(COOKIE_NAME)
    if previous:
        store.delete_session(previous)  # A new login replaces the session of this browser
    token, _ = store.create_session(user.id)
    response = _ok(user, status)
    _set_session(response, request, token)
    return response


_ERROR_DOC = {"model": AuthResponse}


@router.post("/register", status_code=201, response_model=AuthResponse, responses={
    409: {**_ERROR_DOC, "description": "email_taken : un compte existe déjà avec cet email."},
    422: {**_ERROR_DOC, "description": "invalid_request ou invalid_input (nom, email ou mot de passe refusé ; champ dans error.field)."},
})
def register(body: Annotated[RegisterInput, Body()], request: Request):
    """Create the account, then open a session (cookie shoppilot_session)."""
    store = _store(request)
    try:
        user = store.create_user(body.name, body.email, body.password)
    except InvalidUserData as error:
        return _error("invalid_input", str(error), error.field)
    except InvalidPassword as error:
        return _error("invalid_input", str(error), "password")
    except EmailTaken as error:
        return _error("email_taken", str(error), "email")
    return _open_session(request, store, user, 201)


@router.post("/login", response_model=AuthResponse, responses={
    401: {**_ERROR_DOC, "description": "invalid_credentials : message identique que l'email existe ou non."},
    422: {**_ERROR_DOC, "description": "invalid_request : corps de requête invalide."},
})
def login(body: Annotated[LoginInput, Body()], request: Request):
    """Check the email and password, purge expired sessions and open a new session."""
    store = _store(request)
    user = store.authenticate(body.email, body.password)
    if user is None:
        return _error("invalid_credentials", INVALID_CREDENTIALS)
    store.purge_expired_sessions()
    return _open_session(request, store, user, 200)


@router.post("/logout", response_model=AuthResponse)
def logout(request: Request):
    """Revoke only this browser's session; the cookie is always cleared."""
    token = request.cookies.get(COOKIE_NAME)
    if token:
        _store(request).delete_session(token)
    response = _json(200, AuthResponse(status="ok"))
    _clear_session(response, request)
    return response


@router.get("/me", response_model=AuthResponse, responses={
    401: {**_ERROR_DOC, "description": "unauthorized : aucune session valide (absente, expirée ou révoquée)."},
})
def me(request: Request):
    """The connected user (id, name, email)."""
    token = request.cookies.get(COOKIE_NAME)
    user = _store(request).get_session_user(token) if token else None
    if user is None:
        response = _error("unauthorized", UNAUTHORIZED)
        if token:
            _clear_session(response, request)  # Remove a stale cookie
        return response
    return _ok(user)
