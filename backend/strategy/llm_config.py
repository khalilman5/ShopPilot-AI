"""Server-side LLM configuration (never from a client request).

The API key is read from the environment (GEMINI_API_KEY, optionally loaded from the
project's .env by the caller). It is never logged, returned or stored by these helpers.
"""

from __future__ import annotations

import os
from typing import Mapping

KEY_VARIABLE = "GEMINI_API_KEY"


def gemini_api_key(env: Mapping[str, str] | None = None) -> str | None:
    value = (os.environ if env is None else env).get(KEY_VARIABLE, "").strip()
    return value or None


def gemini_configured(env: Mapping[str, str] | None = None) -> bool:
    return gemini_api_key(env) is not None


def gemini_client(env: Mapping[str, str] | None = None):
    """A google-genai client, or None when no key is configured."""
    key = gemini_api_key(env)
    if key is None:
        return None
    from google import genai

    return genai.Client(api_key=key)


def insights_provider(client):
    """The current Part 3 adapter; Part 2 can supply any StructuredLLM instead."""
    if client is None:
        return None
    from .insights import GeminiStructuredLLM

    return GeminiStructuredLLM(client)
