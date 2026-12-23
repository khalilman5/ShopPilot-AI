"""Password hashing with scrypt (Python standard library, no extra dependency).

Stored format (self-describing, so the cost can be raised later):
    scrypt$<n>$<r>$<p>$<salt base64>$<hash base64>
The clear password is never stored, logged or returned.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets

SCHEME = "scrypt"
N, R, P = 2**14, 8, 1  # About 16 MB of memory and a few tens of milliseconds per hash
SALT_BYTES = 16
KEY_BYTES = 32
MAXMEM = 64 * 1024 * 1024
MIN_LENGTH = 8
MAX_LENGTH = 128  # Bounds the work an attacker can request with a huge password


class InvalidPassword(ValueError):
    """The password does not respect the length rules (French message for the merchant)."""


def check_password_rules(password: str) -> None:
    if not isinstance(password, str):
        raise InvalidPassword("Le mot de passe est invalide.")
    if len(password) < MIN_LENGTH:
        raise InvalidPassword(f"Le mot de passe doit contenir au moins {MIN_LENGTH} caractères.")
    if len(password) > MAX_LENGTH:
        raise InvalidPassword(f"Le mot de passe doit contenir au plus {MAX_LENGTH} caractères.")


def _derive(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    return hashlib.scrypt(password.encode("utf-8"), salt=salt, n=n, r=r, p=p,
                          maxmem=MAXMEM, dklen=KEY_BYTES)


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def hash_password(password: str) -> str:
    """Hash a password that respects the rules, with a new random salt."""
    check_password_rules(password)
    salt = secrets.token_bytes(SALT_BYTES)
    return f"{SCHEME}${N}${R}${P}${_b64(salt)}${_b64(_derive(password, salt, N, R, P))}"


def verify_password(password: str, stored: str) -> bool:
    """True when the password matches; False for a wrong password or a malformed hash.

    The comparison is done in constant time (hmac.compare_digest).
    """
    if not isinstance(password, str) or not isinstance(stored, str) or len(password) > MAX_LENGTH:
        return False
    try:
        scheme, n, r, p, salt, expected = stored.split("$")
        if scheme != SCHEME:
            return False
        n, r, p = int(n), int(r), int(p)
        if n > 2**20 or r > 32 or p > 16:  # Refuse a stored cost that could exhaust the server
            return False
        salt_bytes = base64.b64decode(salt, validate=True)
        expected_bytes = base64.b64decode(expected, validate=True)
        candidate = hashlib.scrypt(password.encode("utf-8"), salt=salt_bytes, n=n, r=r, p=p,
                                   maxmem=MAXMEM, dklen=len(expected_bytes))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(candidate, expected_bytes)


# Hash checked when the email is unknown, so that an unknown account and a wrong password
# take about the same time (no account enumeration by timing).
_DUMMY_HASH = f"{SCHEME}${N}${R}${P}${_b64(b'0' * SALT_BYTES)}${_b64(b'0' * KEY_BYTES)}"


def spend_equivalent_time(password: str) -> None:
    verify_password(password, _DUMMY_HASH)
