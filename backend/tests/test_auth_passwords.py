"""Password hashing of the accounts (api/auth/passwords.py)."""

import base64
import time
import unittest
from pathlib import Path

from api.auth import passwords
from api.auth.passwords import InvalidPassword, check_password_rules, hash_password, verify_password

SECRET = "Correct-Horse-42"


class PasswordHashingTest(unittest.TestCase):
    def test_hash_never_contains_the_clear_password(self):
        stored = hash_password(SECRET)
        self.assertNotIn(SECRET, stored)
        self.assertNotIn(SECRET.encode().hex(), stored)
        self.assertNotIn(base64.b64encode(SECRET.encode()).decode(), stored)

    def test_format_is_scrypt_with_its_parameters(self):
        scheme, n, r, p, salt, digest = hash_password(SECRET).split("$")
        self.assertEqual((scheme, int(n), int(r), int(p)), ("scrypt", passwords.N, passwords.R, passwords.P))
        self.assertEqual(len(base64.b64decode(salt)), passwords.SALT_BYTES)
        self.assertEqual(len(base64.b64decode(digest)), passwords.KEY_BYTES)

    def test_random_salt_gives_different_hashes_for_the_same_password(self):
        first, second = hash_password(SECRET), hash_password(SECRET)
        self.assertNotEqual(first, second)
        self.assertNotEqual(first.split("$")[4], second.split("$")[4])
        self.assertTrue(verify_password(SECRET, first))
        self.assertTrue(verify_password(SECRET, second))

    def test_verification(self):
        stored = hash_password(SECRET)
        self.assertTrue(verify_password(SECRET, stored))
        for wrong in ("correct-horse-42", SECRET + " ", SECRET[:-1], "", "x" * 500):
            with self.subTest(wrong=wrong):
                self.assertFalse(verify_password(wrong, stored))

    def test_malformed_or_foreign_hashes_are_refused_without_error(self):
        stored = hash_password(SECRET)
        for bad in ("", "plain", SECRET, stored.replace("scrypt", "md5", 1), stored + "$x",
                    "scrypt$abc$8$1$AAAA$AAAA", "scrypt$16384$8$1$***$AAAA",
                    "scrypt$4194304$8$1$AAAAAAAAAAAAAAAAAAAAAA==$AAAA"):
            with self.subTest(bad=bad):
                self.assertFalse(verify_password(SECRET, bad))
        self.assertFalse(verify_password(None, stored))  # type: ignore[arg-type]

    def test_comparison_is_constant_time(self):
        source = Path(passwords.__file__).read_text(encoding="utf-8")
        self.assertIn("hmac.compare_digest(candidate, expected_bytes)", source)
        self.assertNotIn("candidate == expected", source)

    def test_length_rules(self):
        for short in ("", "1234567"):
            with self.subTest(short=short), self.assertRaises(InvalidPassword):
                hash_password(short)
        with self.assertRaises(InvalidPassword):
            check_password_rules("x" * (passwords.MAX_LENGTH + 1))
        check_password_rules("x" * passwords.MIN_LENGTH)
        check_password_rules("é" * passwords.MAX_LENGTH)
        self.assertTrue(verify_password("mot de passe é ü", hash_password("mot de passe é ü")))

    def test_unknown_account_check_costs_a_real_scrypt(self):
        start = time.perf_counter()
        passwords.spend_equivalent_time(SECRET)
        dummy = time.perf_counter() - start
        stored = hash_password(SECRET)
        start = time.perf_counter()
        verify_password(SECRET, stored)
        real = time.perf_counter() - start
        self.assertGreater(dummy, real / 4)


if __name__ == "__main__":
    unittest.main()
