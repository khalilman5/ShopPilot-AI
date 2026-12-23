"""Users and sessions in data/auth.db (api/auth/storage.py), on temporary databases only."""

import hashlib
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

from api.auth.passwords import InvalidPassword
from api.auth.storage import (
    SESSION_TTL, AuthStore, EmailTaken, InvalidUserData, User, user_db_path,
)
from api.settings import ROOT

SECRET = "Correct-Horse-42"
T0 = datetime(2026, 12, 23, 12, 0, tzinfo=timezone.utc)


def sha(path: Path) -> str | None:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None


class AuthStoreTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.db = self.tmp / "data" / "auth.db"
        self.store = AuthStore(self.db)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def raw(self, sql, params=()):
        with closing(sqlite3.connect(self.db)) as connection:
            return connection.execute(sql, params).fetchall()

    def create(self, email="amal@example.ma", name="Amal", password=SECRET):
        return self.store.create_user(name, email, password, now=T0)

    # ---------- schema ----------

    def test_schema_is_created_in_its_own_database(self):
        self.create()
        tables = {row[0] for row in self.raw("SELECT name FROM sqlite_master WHERE type = 'table'")}
        self.assertEqual(tables, {"users", "sessions"})
        columns = [row[1] for row in self.raw("PRAGMA table_info(users)")]
        self.assertEqual(columns, ["id", "name", "email", "password_hash", "created_at"])
        columns = [row[1] for row in self.raw("PRAGMA table_info(sessions)")]
        self.assertEqual(columns, ["token_hash", "user_id", "created_at", "expires_at"])

    # ---------- users ----------

    def test_password_is_never_stored_in_clear(self):
        user = self.create()
        self.store.create_session(user.id, now=T0)
        content = b"".join(p.read_bytes() for p in self.db.parent.iterdir())
        self.assertNotIn(SECRET.encode(), content)
        (stored,) = self.raw("SELECT password_hash FROM users")[0]
        self.assertTrue(stored.startswith("scrypt$"))
        self.assertNotIn(SECRET, stored)

    def test_public_user_has_no_password_field(self):
        user = self.create()
        self.assertIsInstance(user, User)
        self.assertEqual(set(vars(user)), {"id", "name", "email", "created_at"})
        self.assertNotIn("scrypt", repr(user))

    def test_create_and_read_user(self):
        user = self.create(email="  Amal@Example.MA ", name="  Amal   Bennani ")
        self.assertRegex(user.id, r"^[0-9a-f]{32}$")
        self.assertEqual((user.name, user.email), ("Amal Bennani", "amal@example.ma"))
        self.assertEqual(self.store.get_user(user.id), user)
        self.assertEqual(self.store.get_user_by_email("AMAL@example.ma"), user)
        self.assertIsNone(self.store.get_user("0" * 32))
        self.assertIsNone(self.store.get_user_by_email("pas-un-email"))

    def test_email_is_unique_whatever_its_case(self):
        self.create()
        with self.assertRaises(EmailTaken):
            self.create(email="AMAL@example.ma", name="Autre")
        self.assertEqual(self.raw("SELECT COUNT(*) FROM users")[0][0], 1)

    def test_invalid_input_writes_nothing(self):
        cases = [("", "amal@example.ma", SECRET, "name"), ("x" * 81, "amal@example.ma", SECRET, "name"),
                 ("Amal", "amal", SECRET, "email"), ("Amal", "a@b", SECRET, "email"),
                 ("Amal", "a b@c.ma", SECRET, "email")]
        for name, email, password, field in cases:
            with self.subTest(name=name, email=email), self.assertRaises(InvalidUserData) as caught:
                self.store.create_user(name, email, password)
            self.assertEqual(caught.exception.field, field)
        with self.assertRaises(InvalidPassword):
            self.store.create_user("Amal", "amal@example.ma", "court")
        self.assertFalse(self.db.exists() and self.raw("SELECT COUNT(*) FROM users")[0][0])

    def test_authenticate(self):
        user = self.create()
        self.assertEqual(self.store.authenticate("AMAL@example.ma", SECRET), user)
        self.assertIsNone(self.store.authenticate("amal@example.ma", "Wrong-Password-1"))
        self.assertIsNone(self.store.authenticate("inconnu@example.ma", SECRET))
        self.assertIsNone(self.store.authenticate("pas-un-email", SECRET))
        self.assertIsNone(self.store.authenticate("amal@example.ma", ""))

    # ---------- sessions ----------

    def test_session_token_is_stored_only_as_a_digest(self):
        user = self.create()
        token, session = self.store.create_session(user.id, now=T0)
        self.assertGreaterEqual(len(token), 40)
        ((stored,),) = self.raw("SELECT token_hash FROM sessions")
        self.assertNotEqual(stored, token)
        self.assertEqual(stored, hashlib.sha256(token.encode()).hexdigest())
        self.assertNotIn(token.encode(), self.db.read_bytes())
        self.assertEqual(session.expires_at, T0 + SESSION_TTL)

    def test_tokens_are_unique(self):
        user = self.create()
        tokens = {self.store.create_session(user.id, now=T0)[0] for _ in range(20)}
        self.assertEqual(len(tokens), 20)

    def test_valid_session_gives_its_user(self):
        user = self.create()
        token, _ = self.store.create_session(user.id, now=T0)
        self.assertEqual(self.store.get_session_user(token, now=T0 + timedelta(days=6)), user)
        for bad in ("", "inconnu", token + "x", "x" * 1000):
            with self.subTest(bad=bad[:10]):
                self.assertIsNone(self.store.get_session_user(bad, now=T0))

    def test_expired_session_is_detected_and_deleted(self):
        user = self.create()
        token, _ = self.store.create_session(user.id, ttl=timedelta(hours=1), now=T0)
        self.assertIsNotNone(self.store.get_session(token, now=T0 + timedelta(minutes=59)))
        self.assertIsNone(self.store.get_session(token, now=T0 + timedelta(hours=1)))
        self.assertEqual(self.raw("SELECT COUNT(*) FROM sessions")[0][0], 0)
        # Even with a clock going back, the deleted session does not come back.
        self.assertIsNone(self.store.get_session(token, now=T0))

    def test_purge_removes_only_expired_sessions(self):
        user = self.create()
        old, _ = self.store.create_session(user.id, ttl=timedelta(hours=1), now=T0)
        fresh, _ = self.store.create_session(user.id, now=T0)
        self.assertEqual(self.store.purge_expired_sessions(now=T0 + timedelta(hours=2)), 1)
        self.assertIsNone(self.store.get_session(old, now=T0))
        self.assertIsNotNone(self.store.get_session(fresh, now=T0 + timedelta(hours=2)))

    def test_logout_invalidates_only_that_session(self):
        user = self.create()
        first, _ = self.store.create_session(user.id, now=T0)
        second, _ = self.store.create_session(user.id, now=T0)
        self.assertTrue(self.store.delete_session(first))
        self.assertFalse(self.store.delete_session(first))
        self.assertIsNone(self.store.get_session(first, now=T0))
        self.assertIsNotNone(self.store.get_session(second, now=T0))
        self.assertEqual(self.store.delete_user_sessions(user.id), 1)
        self.assertIsNone(self.store.get_session(second, now=T0))

    def test_session_requires_an_existing_user_and_a_positive_ttl(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.store.create_session("0" * 32, now=T0)
        user = self.create()
        with self.assertRaises(ValueError):
            self.store.create_session(user.id, ttl=timedelta(0), now=T0)
        with self.assertRaises(ValueError):
            self.store.create_session(user.id, now=datetime(2026, 12, 23))  # naive datetime

    # ---------- per-user shop databases ----------

    def test_user_database_path_is_inside_the_users_folder_and_not_created(self):
        user = self.create()
        users_dir = self.tmp / "data" / "users"
        path = user_db_path(users_dir, user.id)
        self.assertEqual(path, users_dir / f"{user.id}.db")
        self.assertFalse(path.exists())
        for bad in ("../shoppilot", "default", "", "0" * 31, "G" * 32, f"{user.id}/../x"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                user_db_path(users_dir, bad)

    def test_existing_shop_data_is_never_touched(self):
        data = ROOT / "data"
        before = {name: sha(data / name) for name in ("shoppilot.db", "shoppilot_demo.db", "auth.db")}
        user = self.create()
        self.store.authenticate(user.email, SECRET)
        self.store.create_session(user.id, now=T0)
        after = {name: sha(data / name) for name in before}
        self.assertEqual(before, after)  # Also proves the real data/auth.db is neither created nor changed


if __name__ == "__main__":
    unittest.main()
