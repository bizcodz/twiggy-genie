from datetime import UTC, datetime, timedelta
from secrets import token_urlsafe
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4
from app.security import token_digest

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import get_engine
from app.dependencies import get_db
from app.main import app
from app.models import User, UserSession




class AuthIntegration(TestCase):

    def counts(self, conn):
        users = (
            select(func.count())
            .select_from(User)
            .where(User.id.in_(self.users))
        )

        sessions = (
            select(func.count())
            .select_from(UserSession)
            .where(UserSession.id.in_(self.sessions))
        )

        return conn.scalar(users), conn.scalar(sessions)

    def check_cleanup(self):
        with get_engine().connect() as conn:
            remaining = self.counts(conn)

            print("Remaining test records:", remaining)

            self.assertEqual(
                remaining,
                (0, 0)
            )


    def test_auth_flow(self):
        self.users = set()
        self.sessions = set()

        with get_engine().connect() as conn:
            self.conn = conn
            tx = conn.begin()

            self.addCleanup(self.check_cleanup)

            def test_db():
                with Session(
                    bind=conn,
                    join_transaction_mode="create_savepoint"
                ) as db:
                    yield db

            try:
                with patch.dict(
                    app.dependency_overrides,
                    {get_db: test_db}
                ):
                    with patch(
                        "app.dependencies.get_engine",
                        side_effect=AssertionError(
                            "Unexpected database connection"
                        )
                    ):
                        with TestClient(
                            app,
                            raise_server_exceptions=False
                        ) as client:

                            self.client = client
                            self.exercise_routes()

                print("\nTracked users:", len(self.users))
                print("Tracked sessions:", len(self.sessions))
                print("Database counts:", self.counts(conn))

                self.assertTrue(tx.is_active)

                self.assertEqual(
                    self.counts(conn),
                    (3, 4)
                )

            finally:
                tx.rollback()
                print("Outer transaction rolled back")

    def issue(self, path, data, expected=200):
        res = self.client.post(
            "/api/" + path,
            json=data
        )

        self.assertEqual(
            res.status_code,
            expected,
            path
        )

        self.assertEqual(
            set(res.json()),
            {"token"}
        )

        self.assertEqual(
            res.headers.get("cache-control"),
            "no-store"
        )

        token = res.json()["token"]

        self.assertTrue(
            isinstance(token, str) and bool(token)
        )

        stmt = select(
            UserSession.user_id,
            UserSession.id
        ).where(
            UserSession.token_hash == token_digest(token)
        )

        record = self.conn.execute(stmt).one_or_none()

        self.assertIsNotNone(
            record,
            f"Session missing from test transaction: {path}"
        )

        self.users.add(record[0])
        self.sessions.add(record[1])

        print(f"{path} OK")

        return {
            "Authorization": "Bearer " + token
        }

    def me(self, headers, expected=200):
        res = self.client.get(
            "/api/auth/me",
            headers=headers
        )

        self.assertEqual(
            res.status_code,
            expected
        )

        self.assertFalse(
            {
                "password_hash",
                "token_hash",
                "token",
                "password"
            } & set(res.json())
        )

        return res.json()



    def exercise_routes(self):
        profile = {
            "city": "Bengaluru",
            "diet": "veg",
            "allergens": ["peanut"],
            "budget": 500,
        }

        login = {
            "email": f"{uuid4().hex}@example.com",
            "password": token_urlsafe(24)
        }

        signup = {
            **profile,
            **login,
            "address": "Test address"
        }

        self.me({}, 401)

        self.me(
            {"Authorization": "Bearer invalid"},
            401
        )

        first = self.issue(
            "auth/signup",
            signup,
            201
        )

        user = self.me(first)

        self.assertEqual(user["kind"], "registered")
        self.assertEqual(user["budget"], 500)
        self.assertEqual(user["address"], "Test address")

        print("Signup and profile verification OK")

        duplicate = {
            **signup,
            "email": login["email"].upper()
        }

        res = self.client.post(
            "/api/auth/signup",
            json=duplicate
        )

        self.assertEqual(res.status_code, 409)

        print("Duplicate signup prevention OK")

        wrong = {
            **login,
            "password": token_urlsafe(24)
        }

        res = self.client.post(
            "/api/auth/login",
            json=wrong
        )

        self.assertEqual(res.status_code, 401)

        print("Incorrect password rejection OK")

        second = self.issue(
            "auth/login",
            login
        )

        self.assertTrue(first != second)

        self.assertEqual(
            self.me(second)["id"],
            user["id"]
        )

        print("Login verification OK")

        res = self.client.post(
            "/api/auth/logout",
            headers=first
        )

        self.assertEqual(res.status_code, 200)

        self.me(first, 401)
        self.me(second)

        print("Logout and session isolation OK")

        a = self.issue("eval/token", profile)
        b = self.issue("eval/token", profile)

        one = self.me(a)
        two = self.me(b)

        self.assertEqual(
            len({
                user["id"],
                one["id"],
                two["id"]
            }),
            3
        )

        for account in (one, two):
            self.assertEqual(account["kind"], "eval")
            self.assertIsNone(account["email"])

            for key, value in profile.items():
                self.assertEqual(account[key], value)

        print("Evaluation user isolation OK")

        with patch(
            "app.dependencies.datetime"
        ) as clock:

            clock.now.return_value = (
                datetime.now(UTC)
                + timedelta(hours=25)
            )

            self.me(b, 401)

        print("Session expiry OK")

        bad = {
            **profile,
            "allergens": ["unknown"]
        }

        res = self.client.post(
            "/api/eval/token",
            json=bad
        )

        self.assertEqual(res.status_code, 422)

        print("Invalid allergen rejection OK")