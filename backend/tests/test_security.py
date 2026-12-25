from datetime import UTC, datetime, timedelta
from secrets import token_urlsafe
from unittest import TestCase
from uuid import uuid4

from app.security import (
    hash_password,
    new_session,
    token_digest,
    verify_password,
)


class SecurityTests(TestCase):

    def test_passwords(self):
        password = token_urlsafe(24)

        stored = hash_password(password)

        self.assertTrue(stored.startswith("$argon2id$"))

        self.assertTrue(
            stored != hash_password(password)
        )

        self.assertTrue(
            verify_password(password, stored)
        )

        self.assertFalse(
            verify_password(password + "x", stored)
        )

        self.assertFalse(
            verify_password(password, None)
        )

        self.assertFalse(
            verify_password(password, "invalid")
        )

    def test_token_storage(self):
        now = datetime.now(UTC)

        user_id = uuid4()

        token, session = new_session(user_id, now)

        other_token, _ = new_session(user_id, now)

        self.assertTrue(token != other_token)

        self.assertEqual(session.user_id, user_id)

        self.assertEqual(len(session.token_hash), 32)

        self.assertTrue(
            session.token_hash == token_digest(token)
        )

        self.assertTrue(
            session.token_hash != token_digest(other_token)
        )

    def test_expiry_and_revocation(self):
        now = datetime.now(UTC)

        _, session = new_session(uuid4(), now)

        self.assertTrue(session.is_active(now))

        self.assertEqual(
            session.expires_at,
            now + timedelta(hours=24)
        )

        self.assertFalse(
            session.is_active(session.expires_at)
        )

        session.revoked_at = now

        self.assertFalse(session.is_active(now))

    def test_naive_time_rejected(self):
        with self.assertRaises(ValueError):
            new_session(
                uuid4(),
                datetime(2026, 12, 25)
            )