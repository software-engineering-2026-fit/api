from uuid import UUID, uuid4

from app.auth.security import hash_password
from app.models import Exercise, User, Workout
from tests.api_test_case import ApiTestCase


class SecurityHardeningTests(ApiTestCase):
    def test_public_user_routes_hide_email_and_flags_and_banned_users(self) -> None:
        banned_user = User(
            email="banned@example.com",
            name="Banned User",
            hashed_password="hash",
            is_banned=True,
            ban_reason="Abuse",
        )
        self.session.add(banned_user)
        self.session.commit()

        with self.client() as client:
            users = client.get("/users/")
            detail = client.get(f"/users/{self.user_id}")
            banned_detail = client.get(f"/users/{banned_user.id}")

        self.assertEqual(users.status_code, 200)
        self.assertEqual(len(users.json()), 1)
        self.assertEqual(set(users.json()[0].keys()), {"id", "name"})
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(set(detail.json().keys()), {"id", "name"})
        self.assertEqual(banned_detail.status_code, 404)

    def test_workout_members_hide_email_and_direct_share_is_disabled(self) -> None:
        other_user = User(
            email="other@example.com",
            name="Other User",
            hashed_password="hash",
        )
        self.session.add(other_user)
        self.session.commit()

        with self.client() as client:
            created = client.post("/workouts/", json={"name": "Private Plan"})
            workout_id = created.json()["id"]
            members = client.get(f"/workouts/{workout_id}/users")
            direct_share = client.post(
                f"/workouts/{workout_id}/share",
                json={"user_id": str(other_user.id)},
            )

        self.assertEqual(created.status_code, 201)
        self.assertNotIn("share_code", created.json())
        self.assertIn("is_owner", created.json())
        self.assertEqual(members.status_code, 200)
        self.assertEqual(set(members.json()[0].keys()), {"user_id", "name", "owner"})
        self.assertEqual(direct_share.status_code, 404)

    def test_cookie_based_refresh_and_logout_flow(self) -> None:
        user = self.session.get(User, self.user_id)
        user.hashed_password = hash_password("strong-password")
        self.session.add(user)
        self.session.commit()

        with self.client() as client:
            login = client.post(
                "/auth/token",
                data={"username": "  API-TEST@EXAMPLE.COM  ", "password": "strong-password"},
            )
            self.assertEqual(login.status_code, 200, login.text)
            self.assertIn("refresh_token", login.cookies)

            refreshed = client.post("/auth/refresh")
            self.assertEqual(refreshed.status_code, 200, refreshed.text)
            self.assertIn("access_token", refreshed.json())

            logged_out = client.post("/auth/logout")
            self.assertEqual(logged_out.status_code, 204)

            after_logout = client.post("/auth/refresh")
            self.assertEqual(after_logout.status_code, 401)

    def test_register_validates_password_email_and_rate_limits(self) -> None:
        with self.client() as client:
            bad_email = client.post(
                "/auth/register",
                json={"email": "not-an-email", "name": "User", "password": "password123"},
            )
            short_pw = client.post(
                "/auth/register",
                json={"email": "valid@example.com", "name": "User", "password": "short"},
            )
            valid = client.post(
                "/auth/register",
                json={"email": "  NewUser@Example.com ", "name": " New User ", "password": "password123"},
            )
            duplicate_case = client.post(
                "/auth/register",
                json={"email": "newuser@example.com", "name": "Dup", "password": "password123"},
            )
            fifth = client.post(
                "/auth/register",
                json={"email": "fifth@example.com", "name": "Fifth", "password": "password123"},
            )
            rate_limited = client.post(
                "/auth/register",
                json={"email": "sixth@example.com", "name": "Sixth", "password": "password123"},
            )

        self.assertEqual(bad_email.status_code, 422)
        self.assertEqual(short_pw.status_code, 422)
        self.assertEqual(valid.status_code, 201, valid.text)
        self.assertEqual(valid.json()["email"], "newuser@example.com")
        self.assertEqual(duplicate_case.status_code, 409)
        self.assertEqual(fifth.status_code, 201)
        self.assertEqual(rate_limited.status_code, 429)

    def test_report_validation_and_boolean_rating_rejection(self) -> None:
        other_user = User(
            email="author@example.com",
            name="Author",
            hashed_password="hash",
        )
        self.session.add(other_user)
        self.session.commit()

        private_workout = Workout(
            name="Secret Plan",
            created_by_id=other_user.id,
            is_published=False,
        )
        official_workout = Workout(
            name="Official Plan",
            created_by_id=other_user.id,
            is_published=True,
            is_official=True,
        )
        official_exercise = Exercise(
            name="Official Press",
            is_official=True,
        )
        self.session.add(private_workout)
        self.session.add(official_workout)
        self.session.add(official_exercise)
        self.session.commit()

        with self.client() as client:
            missing_report = client.post(
                "/social/report",
                json={"content_type": "workout", "content_id": str(uuid4()), "reason": "Spam"},
            )
            private_report = client.post(
                "/social/report",
                json={"content_type": "workout", "content_id": str(private_workout.id), "reason": "Spam"},
            )
            official_workout_report = client.post(
                "/social/report",
                json={"content_type": "workout", "content_id": str(official_workout.id), "reason": "Spam"},
            )
            official_exercise_report = client.post(
                "/social/report",
                json={"content_type": "exercise", "content_id": str(official_exercise.id), "reason": "Spam"},
            )
            self_user_report = client.post(
                "/social/report",
                json={"content_type": "user", "content_id": str(self.user_id), "reason": "Self"},
            )
            bool_rating = client.post(
                f"/social/workouts/{official_workout.id}/rate",
                json={"rating": True},
            )

        self.assertEqual(missing_report.status_code, 404)
        self.assertEqual(private_report.status_code, 404)
        self.assertEqual(official_workout_report.status_code, 403)
        self.assertEqual(official_exercise_report.status_code, 403)
        self.assertEqual(self_user_report.status_code, 403)
        self.assertEqual(bool_rating.status_code, 422)

    def test_ended_session_rejects_log_edit_and_allows_delete(self) -> None:
        exercise = Exercise(name="Row", is_official=True)
        self.session.add(exercise)
        self.session.commit()

        with self.client() as client:
            workout = client.post("/workouts/", json={"name": "Back Day"})
            workout_id = workout.json()["id"]
            client.post(
                f"/workouts/{workout_id}/exercises",
                json={"exercise_id": str(exercise.id)},
            )
            session_resp = client.post("/workout-sessions/", json={"workout_id": workout_id})
            session_id = session_resp.json()["id"]
            log_resp = client.post(
                f"/workout-sessions/{session_id}/logs",
                json={"exercise_id": str(exercise.id), "reps": 10, "weight": 50},
            )
            log_id = log_resp.json()["id"]
            client.post(f"/workout-sessions/{session_id}/end")

            edited = client.patch(
                f"/workout-sessions/{session_id}/logs/{log_id}",
                json={"reps": 12},
            )
            deleted = client.delete(f"/workout-sessions/{session_id}/logs/{log_id}")

        self.assertEqual(edited.status_code, 409)
        self.assertEqual(deleted.status_code, 204)
