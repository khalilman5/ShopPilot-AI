"""Request and response models of /api/auth (same error envelope as the other routes)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

AuthErrorCode = Literal[
    "invalid_request", "invalid_input", "email_taken", "invalid_credentials", "unauthorized",
    "internal_error",
]
AUTH_HTTP_STATUS = {
    "invalid_request": 422, "invalid_input": 422, "email_taken": 409,
    "invalid_credentials": 401, "unauthorized": 401, "internal_error": 500,
}


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


# Field sizes are only a coarse bound against oversized bodies (invalid_request);
# the real rules (name, email, password length) are those of api.auth (invalid_input).
class RegisterInput(_Model):
    name: str = Field(max_length=200)
    email: str = Field(max_length=320)
    password: str = Field(max_length=1024)


class LoginInput(_Model):
    email: str = Field(max_length=320)
    password: str = Field(max_length=1024)


class AuthUser(_Model):
    """What the client may know about the account: never the password hash or the token."""
    id: str
    name: str
    email: str


class AuthError(_Model):
    code: AuthErrorCode
    message: str  # French, for the merchant
    field: str | None = None


class AuthResponse(_Model):
    status: Literal["ok", "error"]
    user: AuthUser | None = None
    error: AuthError | None = None


class UnauthorizedError(_Model):
    code: Literal["unauthorized"]
    message: str
    field: None = None


class UnauthorizedResponse(_Model):
    """Answer of a protected route without a valid session (authentication enabled)."""
    status: Literal["error"]
    error: UnauthorizedError


UNAUTHORIZED_DOC = {401: {"model": UnauthorizedResponse, "description":
    "unauthorized : aucune session valide (seulement quand l'authentification est activée)."}}
