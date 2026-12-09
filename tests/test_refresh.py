"""Refresh tokens and logout: rotation, revocation, expiry, and one session not touching another."""
import asyncio
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

try:                                     # `python -m unittest discover -s tests`
    import test_auth as harness
except ImportError:                      # `python -m unittest discover` from the repo root
    from tests import test_auth as harness

import httpx  # noqa: E402
import jwt  # noqa: E402

from utils.security import hash_refresh_token  # noqa: E402


class RefreshTokenTest(unittest.TestCase):
    def setUp(self):
        harness.USERS.clear()
        harness.PROJECTS.clear()
        harness.ASSETS.clear()
        harness.REFRESH_ROWS.clear()
        self.app = harness.build_app()

    # ---------------- helpers ----------------

    def call(self, method, url, **kwargs):
        async def go():
            transport = httpx.ASGITransport(app=self.app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                return await client.request(method, url, **kwargs)

        return asyncio.run(go())

    def register(self, email="a@example.com", password="secret123"):
        return self.call("POST", "/api/v1/auth/register", json={"email": email, "password": password})

    def login(self, email="a@example.com", password="secret123"):
        return self.call("POST", "/api/v1/auth/login", json={"email": email, "password": password})

    def refresh(self, token):
        return self.call("POST", "/api/v1/auth/refresh", json={"refresh_token": token})

    def logout(self, token):
        return self.call("POST", "/api/v1/auth/logout", json={"refresh_token": token})

    def logout_all(self, access_token=None):
        headers = {"Authorization": f"Bearer {access_token}"} if access_token else {}
        return self.call("POST", "/api/v1/auth/logout-all", headers=headers)

    def session(self, email="a@example.com", password="secret123"):
        body = self.login(email, password).json()
        return body["access_token"], body["refresh_token"]

    def row(self, raw_token):
        return harness.REFRESH_ROWS[hash_refresh_token(raw_token)]

    # ---------------- login ----------------

    def test_login_returns_a_refresh_token_and_stores_only_its_hash(self):
        self.register()
        response = self.login()
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertTrue(body["refresh_token"])
        self.assertEqual(body["expires_in"], harness.SETTINGS.JWT_EXPIRE_MINUTES * 60)
        self.assertEqual(body["refresh_expires_in"], harness.SETTINGS.REFRESH_TOKEN_EXPIRE_DAYS * 86400)
        # the raw token is nowhere in the store, only its SHA-256
        self.assertNotIn(body["refresh_token"], harness.REFRESH_ROWS)
        self.assertIn(hash_refresh_token(body["refresh_token"]), harness.REFRESH_ROWS)
        row = self.row(body["refresh_token"])
        self.assertIsNone(row.revoked_at)
        self.assertGreater(row.expires_at, datetime.now(timezone.utc))

    # ---------------- refresh ----------------

    def test_refresh_returns_a_new_pair_and_rotates_the_token(self):
        self.register()
        _, refresh_token = self.session()

        response = self.refresh(refresh_token)
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["signal"], "refresh_success")
        self.assertNotEqual(body["refresh_token"], refresh_token)

        payload = jwt.decode(body["access_token"], harness.SETTINGS.JWT_SECRET,
                             algorithms=[harness.SETTINGS.JWT_ALGORITHM])
        self.assertEqual(payload["sub"], str(harness.USERS["a@example.com"].user_id))

        # the presented token is revoked, the new one is live
        self.assertIsNotNone(self.row(refresh_token).revoked_at)
        self.assertIsNone(self.row(body["refresh_token"]).revoked_at)

    def test_a_rotated_token_cannot_be_used_twice(self):
        self.register()
        _, refresh_token = self.session()
        self.assertEqual(self.refresh(refresh_token).status_code, 200)
        second = self.refresh(refresh_token)
        self.assertEqual(second.status_code, 401)
        self.assertEqual(second.json()["signal"], "invalid_refresh_token")

    def test_a_revoked_token_is_rejected(self):
        self.register()
        _, refresh_token = self.session()
        self.assertEqual(self.logout(refresh_token).status_code, 200)
        self.assertEqual(self.refresh(refresh_token).status_code, 401)

    def test_an_expired_token_is_rejected(self):
        self.register()
        _, refresh_token = self.session()
        self.row(refresh_token).expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        response = self.refresh(refresh_token)
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["signal"], "invalid_refresh_token")

    def test_an_unknown_token_is_rejected(self):
        self.register()
        self.assertEqual(self.refresh("never-issued").status_code, 401)

    def test_a_token_of_a_deleted_user_is_rejected(self):
        self.register()
        _, refresh_token = self.session()
        harness.USERS.clear()
        self.assertEqual(self.refresh(refresh_token).status_code, 401)

    # ---------------- logout ----------------

    def test_logout_then_refresh_fails(self):
        self.register()
        _, refresh_token = self.session()
        response = self.logout(refresh_token)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["revoked"], 1)
        self.assertEqual(self.refresh(refresh_token).status_code, 401)

    def test_logout_leaves_another_session_alone(self):
        self.register()
        _, first = self.session()
        _, second = self.session()

        self.assertEqual(self.logout(first).status_code, 200)
        self.assertEqual(self.refresh(first).status_code, 401)
        self.assertEqual(self.refresh(second).status_code, 200)

    def test_logout_of_an_unknown_token_is_still_200(self):
        self.register()
        response = self.logout("never-issued")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["revoked"], 0)

    # ---------------- logout-all ----------------

    def test_logout_all_needs_an_access_token(self):
        self.register()
        self.assertEqual(self.logout_all().status_code, 401)

    def test_logout_all_revokes_every_session_of_that_user_only(self):
        self.register("a@example.com")
        self.register("b@example.com")
        access_a, first = self.session("a@example.com")
        _, second = self.session("a@example.com")
        _, other_user = self.session("b@example.com")

        response = self.logout_all(access_a)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["revoked"], 2)

        self.assertEqual(self.refresh(first).status_code, 401)
        self.assertEqual(self.refresh(second).status_code, 401)
        # the other account's session is untouched
        self.assertEqual(self.refresh(other_user).status_code, 200)


if __name__ == "__main__":
    unittest.main()
