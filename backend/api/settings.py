"""Server configuration of the API. Nothing here can be set by a client request.

Environment variables:
- SHOPPILOT_DEMO=1          use data/shoppilot_demo.db instead of data/shoppilot.db
- SHOPPILOT_PROFILE_ID      profile served by this instance (default "default")
- SHOPPILOT_CORS_ORIGINS    comma-separated origins (default: the local React dev server);
                            "*" is refused
- GEMINI_API_KEY            optional; without it the LLM features report "not configured"
- SHOPPILOT_COOKIE_SECURE=1 send the session cookie only over HTTPS (keep 0 for local http)
- SHOPPILOT_AUTH=1          protect the business and strategy routes with the account session;
                            each user then works on data/users/<id>.db (data/users_demo/ in demo
                            mode). 0 or unset: historical mode, one configured profile, no login.

Accounts (/api/auth) are stored in data/auth.db (data/auth_demo.db in demo mode).
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Mapping

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_ORIGINS = ("http://localhost:5173", "http://127.0.0.1:5173")


@dataclass(frozen=True)
class Settings:
    db_path: Path
    profile_id: str = "default"
    cors_origins: tuple[str, ...] = DEFAULT_ORIGINS
    demo: bool = False
    llm_configured: bool = False
    # Server-side factories (replaced in tests); the key never leaves them.
    gemini_client_factory: Callable[[], object | None] = field(default=None, repr=False)
    simulate: Callable[[str], object] | None = field(default=None, repr=False)
    # Accounts. When not given, both live next to db_path (a temporary folder in tests).
    auth_db_path: Path | None = None
    users_dir: Path | None = None  # One shop database per user (used from phase B3)
    cookie_secure: bool = False  # True only behind HTTPS; local http needs False
    auth_enabled: bool = False  # False: historical single-profile mode (db_path + profile_id)

    def __post_init__(self):
        folder = Path(self.db_path).parent
        if self.auth_db_path is None:
            object.__setattr__(self, "auth_db_path", folder / "auth.db")
        if self.users_dir is None:
            object.__setattr__(self, "users_dir", folder / "users")


def _origins(value: str | None) -> tuple[str, ...]:
    if not value:
        return DEFAULT_ORIGINS
    origins = tuple(o.strip().rstrip("/") for o in value.split(",") if o.strip())
    if "*" in origins:
        raise ValueError("SHOPPILOT_CORS_ORIGINS must list explicit origins, not '*'")
    for origin in origins:
        if not origin.startswith(("http://", "https://")):
            raise ValueError(f"invalid CORS origin: {origin}")
    return origins


def _flag(env: Mapping[str, str], name: str) -> bool:
    value = env.get(name, "").strip()
    if value not in ("", "0", "1"):
        raise ValueError(f"{name} must be 0 or 1")
    return value == "1"


def settings_from_env(env: Mapping[str, str] | None = None) -> Settings:
    env = os.environ if env is None else env
    demo = env.get("SHOPPILOT_DEMO", "").strip() == "1"
    data = ROOT / "data"
    db = data / ("shoppilot_demo.db" if demo else "shoppilot.db")
    profile_id = env.get("SHOPPILOT_PROFILE_ID", "default").strip() or "default"
    from strategy import llm_config

    return Settings(
        db_path=db, profile_id=profile_id, demo=demo,
        auth_db_path=data / ("auth_demo.db" if demo else "auth.db"),
        users_dir=data / ("users_demo" if demo else "users"),
        cookie_secure=env.get("SHOPPILOT_COOKIE_SECURE", "").strip() == "1",
        auth_enabled=_flag(env, "SHOPPILOT_AUTH"),
        llm_configured=llm_config.insights_configured(env),
        cors_origins=_origins(env.get("SHOPPILOT_CORS_ORIGINS")),
        gemini_client_factory=lambda: llm_config.gemini_client(env),
    )
