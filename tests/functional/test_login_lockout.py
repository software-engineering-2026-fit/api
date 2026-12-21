import os
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from app.auth.security import hash_password
from app.models import User
from tests.api_test_case import ApiTestCase


class LoginLockoutTests(ApiTestCase):
    def setUp(self) -> None:
        super().setUp()
        self._env_patch = patch.dict(
            os.environ,
            {
                "RATE_LIMIT_ENABLED": "false",
                "LOGIN_MAX_ATTEMPTS": "5",
                "LOGIN_LOCKOUT_SECONDS": "120",
            },
        )
        self._env_patch.start()
        self.addCleanup(self._env_patch.stop)

        user = self.session.get(User, self.user_id)
        user.hashed_password = hash_password("correct-password")
        self.session.add(user)
        self.session.commit()
        self.email = user.email

    def _reload_user(self) -> User:
        self.session.expire_all()
        user = self.session.get(User, self.user_id)
        assert user is not None
        return user

    def test_locks_after_five_failures_and_rejects_sixth_correct_password(self) -> None:
        base_time = datetime(2026, 12, 21, 12, 0, 0, tzinfo=timezone.utc)
        with patch("app.auth.lockout._utcnow", return_value=base_time):
            with self.client() as client:
                for attempt in range(5):
                    res = client.post(
                        "/auth/token",
                        data={"username": self.email, "password": "wrong-password"},
                    )
                    self.assertEqual(res.status_code, 401, f"attempt {attempt + 1}: {res.text}")

                user = self._reload_user()
                self.assertEqual(user.failed_login_attempts, 0)
                self.assertIsNotNone(user.locked_until)

                # 6th attempt with the CORRECT password must still be rejected
                # and must NOT even call verify_password.
                with patch("app.services.user_service.verify_password") as mock_verify:
                    locked_res = client.post(
                        "/auth/token",
                        data={"username": self.email, "password": "correct-password"},
                    )
                mock_verify.assert_not_called()

        self.assertEqual(locked_res.status_code, 429, locked_res.text)
        self.assertEqual(
            locked_res.json()["detail"],
            "Too many failed login attempts. Try again in 120 seconds.",
        )
        self.assertEqual(locked_res.headers.get("Retry-After"), "120")

    def test_unlocks_after_lockout_duration_passes(self) -> None:
        base_time = datetime(2026, 12, 21, 12, 0, 0, tzinfo=timezone.utc)
        with self.client() as client:
            with patch("app.auth.lockout._utcnow", return_value=base_time):
                for _ in range(5):
                    res = client.post(
                        "/auth/token",
                        data={"username": self.email, "password": "wrong-password"},
                    )
                    self.assertEqual(res.status_code, 401)

            # Still locked after 60 seconds
            with patch(
                "app.auth.lockout._utcnow",
                return_value=base_time + timedelta(seconds=60),
            ):
                still_locked = client.post(
                    "/auth/token",
                    data={"username": self.email, "password": "correct-password"},
                )
            self.assertEqual(still_locked.status_code, 429)
            self.assertEqual(still_locked.headers.get("Retry-After"), "60")
            self.assertEqual(
                still_locked.json()["detail"],
                "Too many failed login attempts. Try again in 60 seconds.",
            )

            # Unlocked after 121 seconds
            with patch(
                "app.auth.lockout._utcnow",
                return_value=base_time + timedelta(seconds=121),
            ):
                unlocked = client.post(
                    "/auth/token",
                    data={"username": self.email, "password": "correct-password"},
                )
        self.assertEqual(unlocked.status_code, 200, unlocked.text)
        user = self._reload_user()
        self.assertEqual(user.failed_login_attempts, 0)
        self.assertIsNone(user.locked_until)

    def test_successful_login_resets_failed_attempts(self) -> None:
        with self.client() as client:
            for _ in range(4):
                res = client.post(
                    "/auth/token",
                    data={"username": self.email, "password": "wrong-password"},
                )
                self.assertEqual(res.status_code, 401)

            self.assertEqual(self._reload_user().failed_login_attempts, 4)

            ok = client.post(
                "/auth/token",
                data={"username": self.email, "password": "correct-password"},
            )
            self.assertEqual(ok.status_code, 200, ok.text)
            self.assertEqual(self._reload_user().failed_login_attempts, 0)
            self.assertIsNone(self._reload_user().locked_until)

            # 4 more failures should not lock since the counter was reset.
            for _ in range(4):
                res = client.post(
                    "/auth/token",
                    data={"username": self.email, "password": "wrong-password"},
                )
                self.assertEqual(res.status_code, 401)
            self.assertIsNone(self._reload_user().locked_until)
            self.assertEqual(self._reload_user().failed_login_attempts, 4)

    def test_change_password_shares_lockout_counter(self) -> None:
        base_time = datetime(2026, 12, 21, 12, 0, 0, tzinfo=timezone.utc)
        with patch("app.auth.lockout._utcnow", return_value=base_time):
            with self.client() as client:
                for _ in range(5):
                    res = client.put(
                        "/auth/password",
                        json={
                            "current_password": "wrong-password",
                            "new_password": "new-password-123",
                        },
                    )
                    self.assertEqual(res.status_code, 400)

                # Now both /auth/password and /auth/token are locked.
                with patch("app.routes.auth.verify_password") as mock_verify:
                    pw_locked = client.put(
                        "/auth/password",
                        json={
                            "current_password": "correct-password",
                            "new_password": "new-password-123",
                        },
                    )
                mock_verify.assert_not_called()

                login_locked = client.post(
                    "/auth/token",
                    data={"username": self.email, "password": "correct-password"},
                )

        self.assertEqual(pw_locked.status_code, 429, pw_locked.text)
        self.assertEqual(pw_locked.headers.get("Retry-After"), "120")
        self.assertEqual(login_locked.status_code, 429, login_locked.text)
        self.assertEqual(login_locked.headers.get("Retry-After"), "120")

    def test_lockout_fields_not_exposed_in_user_read(self) -> None:
        with self.client() as client:
            res = client.get("/auth/me")
        self.assertEqual(res.status_code, 200, res.text)
        body = res.json()
        self.assertNotIn("failed_login_attempts", body)
        self.assertNotIn("locked_until", body)
