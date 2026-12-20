from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlmodel import select

from app.auth.security import get_current_user, hash_password, verify_password
from app.main import app
from app.models import (
    Exercise,
    RefreshToken,
    User,
    Workout,
    WorkoutSession,
    WorkoutSessionLog,
)
from app.services.token_service import hash_refresh_token
from tests.api_test_case import ApiTestCase


class AccountRouteTests(ApiTestCase):
    def test_root_health_and_authenticated_current_user_routes(self) -> None:
        with self.client() as client:
            root = client.get("/")
            health = client.get("/health")
            current_user = client.get("/auth/me")

        self.assertEqual(root.status_code, 200)
        self.assertIn("message", root.json())
        self.assertEqual(health.status_code, 200)
        self.assertEqual(health.json(), {"status": "ok"})
        self.assertEqual(current_user.status_code, 200)
        self.assertEqual(current_user.json()["id"], str(self.user_id))
        self.assertNotIn("hashed_password", current_user.json())

    def test_user_list_detail_and_username_update_routes(self) -> None:
        other_user = User(
            email="another-api-test@example.com",
            name="Another User",
            hashed_password="hash",
        )
        self.session.add(other_user)
        self.session.commit()

        with self.client() as client:
            users = client.get("/users/")
            detail = client.get(f"/users/{self.user_id}")
            updated = client.put(
                "/users/edit/username",
                params={"new_username": "Updated API Test"},
            )
            updated_user = client.get(f"/users/{self.user_id}")

        self.assertEqual(users.status_code, 200)
        self.assertEqual(len(users.json()), 2)
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail.json()["name"], "API Test")
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.json(), {"new_username": "Updated API Test"})
        self.assertEqual(updated_user.json()["name"], "Updated API Test")

    def test_register_rejects_an_existing_email(self) -> None:
        with self.client() as client:
            response = client.post(
                "/auth/register",
                json={
                    "email": self.user.email,
                    "name": "Duplicate User",
                    "password": "password",
                },
            )

        self.assertEqual(response.status_code, 409)
        self.assertEqual(
            response.json()["detail"],
            "A user with this email already exists",
        )

    def test_change_password_requires_correct_current_password(self) -> None:
        user = self.session.get(User, self.user_id)
        user.hashed_password = hash_password("old-password")
        self.session.add(user)
        self.session.commit()

        with self.client() as client:
            login = client.post(
                "/auth/token",
                data={"username": user.email, "password": "old-password"},
            )
            wrong = client.put(
                "/auth/password",
                json={
                    "current_password": "incorrect-password",
                    "new_password": "new-password-123",
                },
            )
            short = client.put(
                "/auth/password",
                json={
                    "current_password": "old-password",
                    "new_password": "short",
                },
            )
            same = client.put(
                "/auth/password",
                json={
                    "current_password": "old-password",
                    "new_password": "old-password",
                },
            )
            changed = client.put(
                "/auth/password",
                json={
                    "current_password": "old-password",
                    "new_password": "new-password-123",
                },
            )
            old_refresh = client.post(
                "/auth/refresh",
                json={"refresh_token": login.json()["refresh_token"]},
            )
            new_refresh = client.post(
                "/auth/refresh",
                json={"refresh_token": changed.json()["refresh_token"]},
            )

        self.assertEqual(wrong.status_code, 400)
        self.assertEqual(short.status_code, 422)
        self.assertEqual(same.status_code, 422)
        self.assertEqual(login.status_code, 200, login.text)
        self.assertEqual(changed.status_code, 200, changed.text)
        changed_body = changed.json()
        self.assertTrue(changed_body["changed"])
        self.assertEqual(changed_body["token_type"], "bearer")
        self.assertGreater(changed_body["expires_in"], 0)
        self.assertTrue(changed_body["access_token"])
        self.assertTrue(changed_body["refresh_token"])
        self.assertEqual(old_refresh.status_code, 401)
        self.assertEqual(new_refresh.status_code, 200, new_refresh.text)
        self.session.expire_all()
        updated = self.session.get(User, self.user_id)
        self.assertTrue(verify_password("new-password-123", updated.hashed_password))
        self.assertFalse(verify_password("old-password", updated.hashed_password))

    def test_refresh_tokens_rotate_revoke_and_authenticate(self) -> None:
        user = self.session.get(User, self.user_id)
        user.hashed_password = hash_password("login-password")
        self.session.add(user)
        self.session.commit()

        saved_override = app.dependency_overrides.pop(get_current_user)
        try:
            with self.client() as client:
                login = client.post(
                    "/auth/token",
                    data={"username": user.email, "password": "login-password"},
                )
                login_body = login.json()
                access_headers = {
                    "Authorization": f"Bearer {login_body['access_token']}"
                }
                current = client.get("/auth/me", headers=access_headers)
                rotated = client.post(
                    "/auth/refresh",
                    json={"refresh_token": login_body["refresh_token"]},
                )
                rotated_body = rotated.json()
                rotated_current = client.get(
                    "/auth/me",
                    headers={
                        "Authorization": f"Bearer {rotated_body['access_token']}"
                    },
                )
                reused = client.post(
                    "/auth/refresh",
                    json={"refresh_token": login_body["refresh_token"]},
                )
                logout = client.post(
                    "/auth/logout",
                    json={"refresh_token": rotated_body["refresh_token"]},
                )
                after_logout = client.post(
                    "/auth/refresh",
                    json={"refresh_token": rotated_body["refresh_token"]},
                )
        finally:
            app.dependency_overrides[get_current_user] = saved_override

        self.assertEqual(login.status_code, 200, login.text)
        self.assertEqual(login_body["token_type"], "bearer")
        self.assertGreater(login_body["expires_in"], 0)
        self.assertTrue(login_body["access_token"])
        self.assertTrue(login_body["refresh_token"])
        self.assertEqual(current.status_code, 200)
        self.assertEqual(current.json()["id"], str(self.user_id))
        self.assertEqual(rotated.status_code, 200, rotated.text)
        self.assertEqual(rotated_body["token_type"], "bearer")
        self.assertNotEqual(
            rotated_body["refresh_token"], login_body["refresh_token"]
        )
        self.assertEqual(rotated_current.status_code, 200)
        self.assertEqual(reused.status_code, 401)
        self.assertEqual(logout.status_code, 204, logout.text)
        self.assertEqual(after_logout.status_code, 401)

        self.session.expire_all()
        stored_tokens = self.session.exec(select(RefreshToken)).all()
        self.assertEqual(len(stored_tokens), 2)
        self.assertTrue(all(token.revoked_at is not None for token in stored_tokens))
        self.assertIn(
            hash_refresh_token(login_body["refresh_token"]),
            {token.token_hash for token in stored_tokens},
        )
        self.assertNotIn(
            login_body["refresh_token"],
            {token.token_hash for token in stored_tokens},
        )
        self.assertNotIn(
            rotated_body["refresh_token"],
            {token.token_hash for token in stored_tokens},
        )

    def test_expired_refresh_token_is_rejected(self) -> None:
        user = self.session.get(User, self.user_id)
        user.hashed_password = hash_password("login-password")
        self.session.add(user)
        self.session.commit()

        with self.client() as client:
            login = client.post(
                "/auth/token",
                data={"username": user.email, "password": "login-password"},
            )
            self.session.expire_all()
            record = self.session.exec(select(RefreshToken)).one()
            record.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
            self.session.add(record)
            self.session.commit()
            refreshed = client.post(
                "/auth/refresh",
                json={"refresh_token": login.json()["refresh_token"]},
            )

        self.assertEqual(login.status_code, 200, login.text)
        self.assertEqual(refreshed.status_code, 401)

    def test_banned_user_cannot_login_refresh_or_use_access_token(self) -> None:
        user = self.session.get(User, self.user_id)
        user.hashed_password = hash_password("login-password")
        self.session.add(user)
        self.session.commit()

        saved_override = app.dependency_overrides.pop(get_current_user)
        try:
            with self.client() as client:
                login = client.post(
                    "/auth/token",
                    data={"username": user.email, "password": "login-password"},
                )
                login_body = login.json()
                banned_user = self.session.get(User, self.user_id)
                banned_user.is_banned = True
                banned_user.ban_reason = "Repeated abuse"
                self.session.add(banned_user)
                self.session.commit()
                current = client.get(
                    "/auth/me",
                    headers={
                        "Authorization": f"Bearer {login_body['access_token']}"
                    },
                )
                refreshed = client.post(
                    "/auth/refresh",
                    json={"refresh_token": login_body["refresh_token"]},
                )
                relogin = client.post(
                    "/auth/token",
                    data={"username": user.email, "password": "login-password"},
                )
        finally:
            app.dependency_overrides[get_current_user] = saved_override

        self.assertEqual(login.status_code, 200, login.text)
        self.assertEqual(current.status_code, 403)
        self.assertEqual(refreshed.status_code, 401)
        self.assertEqual(relogin.status_code, 403)

    def test_delete_account_removes_user_and_owned_data(self) -> None:
        other_user = User(
            email="other-delete-test@example.com",
            name="Other User",
            hashed_password="hash",
        )
        self.session.add(other_user)
        self.session.commit()
        other_user_id = other_user.id
        official_workout = Workout(
            name="Official retention plan",
            created_by_id=self.user_id,
            is_official=True,
            is_published=True,
        )
        self.session.add(official_workout)
        self.session.commit()
        official_workout_id = official_workout.id

        with self.client() as client:
            exercise = client.post(
                "/exercises/",
                json={"name": "Custom exercise"},
            )
            exercise_id = exercise.json()["id"]
            workout = client.post(
                "/workouts/",
                json={"name": "Owned workout"},
            )
            workout_id = workout.json()["id"]
            client.post(
                f"/workouts/{workout_id}/exercises",
                json={"exercise_id": exercise_id},
            )
            workout_session = client.post(
                "/workout-sessions/",
                json={"workout_id": workout_id},
            )
            session_id = workout_session.json()["id"]
            client.post(
                f"/workout-sessions/{session_id}/logs",
                json={"exercise_id": exercise_id, "reps": 5, "weight": 10},
            )
            client.post(f"/social/follow/{other_user_id}")
            deleted = client.delete("/auth/me")

        self.assertEqual(deleted.status_code, 204, deleted.text)
        self.session.expire_all()
        self.assertIsNone(self.session.get(User, self.user_id))
        self.assertIsNotNone(self.session.get(User, other_user_id))
        self.assertIsNone(self.session.get(Workout, UUID(workout_id)))
        self.assertIsNone(self.session.get(WorkoutSession, UUID(session_id)))
        remaining_logs = self.session.exec(select(WorkoutSessionLog)).all()
        self.assertEqual(remaining_logs, [])
        remaining_exercise = self.session.get(Exercise, UUID(exercise_id))
        self.assertIsNotNone(remaining_exercise)
        self.assertIsNone(remaining_exercise.created_by_id)
        retained_workout = self.session.get(Workout, official_workout_id)
        self.assertIsNotNone(retained_workout)
        self.assertIsNone(retained_workout.created_by_id)
