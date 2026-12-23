"""Which shop database a request works on.

- Authentication disabled (historical mode, tests): the database and profile of Settings.
- Authentication enabled: the user of the session cookie, and only their own database
  data/users/<user_id>.db (profile "default" inside it). Nothing sent by the client
  (identifier, path, header) can choose another user's data.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from fastapi import Request

from api.auth.storage import AuthStore, user_db_path
from strategy import storage

SESSION_COOKIE = "shoppilot_session"
USER_PROFILE_ID = "default"  # Each user has one shop, stored in their own database


class NotAuthenticated(Exception):
    """No valid session: answered as HTTP 401 in the usual error envelope (api.main)."""


@dataclass(frozen=True)
class ShopContext:
    db_path: Path
    profile_id: str


def _user_database(users_dir: Path, user_id: str) -> Path:
    """Path of the user's database, created with the existing schema on first use."""
    path = user_db_path(users_dir, user_id)
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        storage.init_db(path)  # Same product_inventory table as data/shoppilot.db
    return path


def shop_context(request: Request) -> ShopContext:
    settings = request.app.state.settings
    if not settings.auth_enabled:
        return ShopContext(db_path=settings.db_path, profile_id=settings.profile_id)
    token = request.cookies.get(SESSION_COOKIE)
    user = AuthStore(settings.auth_db_path).get_session_user(token) if token else None
    if user is None:
        raise NotAuthenticated()
    return ShopContext(db_path=_user_database(settings.users_dir, user.id), profile_id=USER_PROFILE_ID)
