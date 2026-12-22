"""Server configuration of the API. Nothing here can be set by a client request.

Environment variables:
- SHOPPILOT_DEMO=1          use data/shoppilot_demo.db instead of data/shoppilot.db
- SHOPPILOT_PROFILE_ID      profile served by this instance (default "default")
- SHOPPILOT_CORS_ORIGINS    comma-separated origins (default: the local React dev server);
                            "*" is refused
- GEMINI_API_KEY            optional; without it the LLM features report "not configured"

No authentication is implemented: one instance serves one configured profile.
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


def settings_from_env(env: Mapping[str, str] | None = None) -> Settings:
    env = os.environ if env is None else env
    demo = env.get("SHOPPILOT_DEMO", "").strip() == "1"
    db = ROOT / "data" / ("shoppilot_demo.db" if demo else "shoppilot.db")
    profile_id = env.get("SHOPPILOT_PROFILE_ID", "default").strip() or "default"
    from strategy import llm_config

    return Settings(
        db_path=db, profile_id=profile_id, demo=demo,
        llm_configured=llm_config.gemini_configured(env),
        cors_origins=_origins(env.get("SHOPPILOT_CORS_ORIGINS")),
        gemini_client_factory=lambda: llm_config.gemini_client(env),
    )
