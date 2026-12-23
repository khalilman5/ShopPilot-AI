"""Users and sessions in data/auth.db (SQLite), separate from the shop databases.

- Passwords: only the scrypt hash is stored (api.auth.passwords).
- Sessions: the client receives a random token (for an HttpOnly cookie); the database keeps
  only its SHA-256 digest, so a copy of auth.db cannot be used to open a session.
- An expired session is detected on read and deleted.
"""

from __future__ import annotations

import hashlib
import re
import secrets
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .passwords import check_password_rules, hash_password, spend_equivalent_time, verify_password

SESSION_TTL = timedelta(days=7)
NAME_MAX = 80
EMAIL_MAX = 254
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_USER_ID = re.compile(r"^[0-9a-f]{32}$")

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS sessions_user ON sessions(user_id);
CREATE INDEX IF NOT EXISTS sessions_expiry ON sessions(expires_at);
"""


class InvalidUserData(ValueError):
    """Name or email refused (French message; `field` names the input to correct)."""

    def __init__(self, message: str, field: str):
        super().__init__(message)
        self.field = field


class EmailTaken(ValueError):
    """An account already uses this email."""


@dataclass(frozen=True)
class User:
    """Public data of an account: the password hash is never part of it."""
    id: str
    name: str
    email: str
    created_at: datetime


@dataclass(frozen=True)
class Session:
    user_id: str
    created_at: datetime
    expires_at: datetime


def _now(now: datetime | None) -> datetime:
    value = now or datetime.now(timezone.utc)
    if value.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    return value.astimezone(timezone.utc)


def _iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="seconds")


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def normalize_email(email: str) -> str:
    value = email.strip().lower() if isinstance(email, str) else ""
    if not value or len(value) > EMAIL_MAX or not _EMAIL.match(value):
        raise InvalidUserData("Adresse email invalide.", "email")
    return value


def normalize_name(name: str) -> str:
    value = " ".join(name.split()) if isinstance(name, str) else ""
    if not value:
        raise InvalidUserData("Le nom est obligatoire.", "name")
    if len(value) > NAME_MAX:
        raise InvalidUserData(f"Le nom doit contenir au plus {NAME_MAX} caractères.", "name")
    return value


def user_db_path(users_dir: Path, user_id: str) -> Path:
    """Path of a user's own shop database (data/users/<id>.db). Nothing is created here.

    The id is checked so that it can never point outside users_dir.
    """
    if not isinstance(user_id, str) or not _USER_ID.match(user_id):
        raise ValueError("invalid user id")
    return Path(users_dir) / f"{user_id}.db"


class AuthStore:
    """Access to data/auth.db. Each call opens and closes its own connection."""

    def __init__(self, db_path: Path | str):
        self.db_path = Path(db_path)

    def _connect(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.db_path)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.executescript(SCHEMA)
        return connection

    @staticmethod
    def _user(row: sqlite3.Row) -> User:
        return User(id=row["id"], name=row["name"], email=row["email"],
                    created_at=datetime.fromisoformat(row["created_at"]))

    # ---------- users ----------

    def create_user(self, name: str, email: str, password: str, *, now: datetime | None = None) -> User:
        name, email = normalize_name(name), normalize_email(email)
        check_password_rules(password)
        user = User(id=secrets.token_hex(16), name=name, email=email, created_at=_now(now))
        password_hash = hash_password(password)
        try:
            with closing(self._connect()) as connection, connection:
                connection.execute(
                    "INSERT INTO users (id, name, email, password_hash, created_at) VALUES (?, ?, ?, ?, ?)",
                    (user.id, user.name, user.email, password_hash, _iso(user.created_at)))
        except sqlite3.IntegrityError as error:
            if "users.email" in str(error):
                raise EmailTaken("Un compte existe déjà avec cette adresse email.") from None
            raise
        return user

    def get_user(self, user_id: str) -> User | None:
        with closing(self._connect()) as connection:
            row = connection.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return None if row is None else self._user(row)

    def get_user_by_email(self, email: str) -> User | None:
        try:
            email = normalize_email(email)
        except InvalidUserData:
            return None
        with closing(self._connect()) as connection:
            row = connection.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        return None if row is None else self._user(row)

    def authenticate(self, email: str, password: str) -> User | None:
        """The user when the email and password match, otherwise None (same answer and
        about the same time for an unknown email and a wrong password)."""
        try:
            normalized = normalize_email(email)
        except InvalidUserData:
            normalized = None
        row = None
        if normalized is not None:
            with closing(self._connect()) as connection:
                row = connection.execute("SELECT * FROM users WHERE email = ?", (normalized,)).fetchone()
        if row is None:
            spend_equivalent_time(password if isinstance(password, str) else "")
            return None
        return self._user(row) if verify_password(password, row["password_hash"]) else None

    # ---------- sessions ----------

    def create_session(self, user_id: str, *, ttl: timedelta = SESSION_TTL,
                       now: datetime | None = None) -> tuple[str, Session]:
        """Open a session; returns the token for the cookie (shown once, never stored)."""
        if ttl <= timedelta(0):
            raise ValueError("ttl must be positive")
        created = _now(now)
        session = Session(user_id=user_id, created_at=created, expires_at=created + ttl)
        token = secrets.token_urlsafe(32)
        with closing(self._connect()) as connection, connection:
            connection.execute(
                "INSERT INTO sessions (token_hash, user_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
                (_token_hash(token), user_id, _iso(session.created_at), _iso(session.expires_at)))
        return token, session

    def get_session(self, token: str, *, now: datetime | None = None) -> Session | None:
        """The valid session of a token; an expired session is deleted and gives None."""
        if not isinstance(token, str) or not token or len(token) > 512:
            return None
        digest = _token_hash(token)
        with closing(self._connect()) as connection, connection:
            row = connection.execute("SELECT * FROM sessions WHERE token_hash = ?", (digest,)).fetchone()
            if row is None:
                return None
            session = Session(user_id=row["user_id"],
                              created_at=datetime.fromisoformat(row["created_at"]),
                              expires_at=datetime.fromisoformat(row["expires_at"]))
            if session.expires_at <= _now(now):
                connection.execute("DELETE FROM sessions WHERE token_hash = ?", (digest,))
                return None
        return session

    def get_session_user(self, token: str, *, now: datetime | None = None) -> User | None:
        session = self.get_session(token, now=now)
        return None if session is None else self.get_user(session.user_id)

    def delete_session(self, token: str) -> bool:
        """Log out: True when a session was deleted."""
        if not isinstance(token, str) or not token:
            return False
        with closing(self._connect()) as connection, connection:
            cursor = connection.execute("DELETE FROM sessions WHERE token_hash = ?", (_token_hash(token),))
        return cursor.rowcount > 0

    def delete_user_sessions(self, user_id: str) -> int:
        with closing(self._connect()) as connection, connection:
            cursor = connection.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
        return cursor.rowcount

    def purge_expired_sessions(self, *, now: datetime | None = None) -> int:
        with closing(self._connect()) as connection, connection:
            cursor = connection.execute("DELETE FROM sessions WHERE expires_at <= ?", (_iso(_now(now)),))
        return cursor.rowcount
