from sqlmodel import select

from app.models import (
    Exercise,
    User,
    UserWorkout,
    Workout,
)
from tests.api_test_case import ApiTestCase


class VisibilityTests(ApiTestCase):
    def _create_other_user(
        self,
        email: str = "other@example.com",
        name: str = "Other User",
        *,
        is_banned: bool = False,
        ban_reason: str | None = None,
    ) -> User:
        other = User(
            email=email,
            name=name,
            hashed_password="hash",
            is_banned=is_banned,
            ban_reason=ban_reason,
        )
        self.session.add(other)
        self.session.commit()
        self.session.refresh(other)
        return other

    def test_v1_profile_hides_ratings_on_non_public_workouts(self) -> None:
        owner_id = self.user_id
        other = self._create_other_user(email="rater@example.com", name="Rater")

        with self.client() as client:
            created = client.post("/workouts/", json={"name": "Later Unpublished"})
            workout_id = created.json()["id"]
            self.assertEqual(
                client.post(f"/workouts/{workout_id}/publish").status_code, 200
            )

            self.user_id = other.id
            rated = client.post(
                f"/social/workouts/{workout_id}/rate",
                json={"rating": 4},
            )
            self.assertEqual(rated.status_code, 200)

            profile_while_public = client.get(f"/users/{other.id}/profile")
            self.assertEqual(
                [r["workout_id"] for r in profile_while_public.json()["ratings"]],
                [workout_id],
            )

            # Owner unpublishes the workout; rating must disappear from profile.
            self.user_id = owner_id
            self.assertEqual(
                client.post(f"/workouts/{workout_id}/unpublish").status_code, 200
            )

            self.user_id = other.id
            profile_after_unpublish = client.get(f"/users/{other.id}/profile")
            self.assertEqual(profile_after_unpublish.json()["ratings"], [])

    def test_v2_owner_cannot_see_auto_joined_session_users(self) -> None:
        owner_id = self.user_id
        trainee = self._create_other_user(
            email="trainee@example.com", name="Private Trainee"
        )

        with self.client() as client:
            exercise = client.post("/exercises/", json={"name": "Pull Up"})
            exercise_id = exercise.json()["id"]
            workout = client.post("/workouts/", json={"name": "Public Plan"})
            workout_id = workout.json()["id"]
            self.assertEqual(
                client.post(
                    f"/workouts/{workout_id}/exercises",
                    json={"exercise_id": exercise_id},
                ).status_code,
                201,
            )
            self.assertEqual(
                client.post(f"/workouts/{workout_id}/publish").status_code, 200
            )

            # Trainee starts a session and logs sets on the published workout.
            self.user_id = trainee.id
            started = client.post(
                "/workout-sessions/",
                json={"workout_id": workout_id},
            )
            self.assertEqual(started.status_code, 201, started.text)
            session_id = started.json()["id"]
            logged = client.post(
                f"/workout-sessions/{session_id}/logs",
                json={"exercise_id": exercise_id, "reps": 10},
            )
            self.assertEqual(logged.status_code, 201, logged.text)

            # Owner fetches /workouts/{id}/users and must only see themselves.
            self.user_id = owner_id
            members = client.get(f"/workouts/{workout_id}/users")

        self.assertEqual(members.status_code, 200)
        self.assertEqual(
            [m["user_id"] for m in members.json()],
            [str(owner_id)],
        )
        self.assertTrue(members.json()[0]["owner"])

    def test_v4_no_email_leak_and_banned_users_hidden(self) -> None:
        owner_id = self.user_id
        other = self._create_other_user(
            email="secret-other@example.com", name="Visible User"
        )
        banned = self._create_other_user(
            email="banned@example.com",
            name="Banned User",
            is_banned=True,
            ban_reason="Policy violation",
        )

        with self.client() as client:
            users_res = client.get("/users/")
            other_res = client.get(f"/users/{other.id}")
            other_profile = client.get(f"/users/{other.id}/profile")
            banned_res = client.get(f"/users/{banned.id}")
            banned_profile = client.get(f"/users/{banned.id}/profile")
            workout = client.post("/workouts/", json={"name": "Email Check"})
            workout_members = client.get(f"/workouts/{workout.json()['id']}/users")

        self.assertEqual(users_res.status_code, 200)
        user_ids = {u["id"] for u in users_res.json()}
        self.assertIn(str(owner_id), user_ids)
        self.assertIn(str(other.id), user_ids)
        self.assertNotIn(str(banned.id), user_ids)
        for u in users_res.json():
            self.assertNotIn("email", u)

        self.assertEqual(other_res.status_code, 200)
        self.assertNotIn("email", other_res.json())
        self.assertEqual(other_profile.status_code, 200)
        self.assertNotIn("email", other_profile.json())
        self.assertEqual(banned_res.status_code, 404)
        self.assertEqual(banned_profile.status_code, 404)
        for member in workout_members.json():
            self.assertNotIn("email", member)

    def test_v5_custom_exercises_private_until_promoted_official(self) -> None:
        creator_id = self.user_id
        other = self._create_other_user(
            email="other-ex@example.com", name="Other Lifter"
        )
        admin = self._create_other_user(
            email="admin-ex@example.com", name="Admin"
        )
        admin.is_admin = True
        self.session.add(admin)
        self.session.commit()

        with self.client() as client:
            created_ex = client.post(
                "/exercises/",
                json={"name": "My Secret Lift", "muscle_group": "Back"},
            )
            self.assertEqual(created_ex.status_code, 201)
            ex_id = created_ex.json()["id"]
            self.assertEqual(created_ex.json()["created_by_id"], str(creator_id))
            self.assertIsNone(created_ex.json()["is_flagged"])

            # Other user cannot list, read, add to workout, report, or set availability.
            self.user_id = other.id
            other_list = client.get("/exercises/")
            other_detail = client.get(f"/exercises/{ex_id}")
            other_workout = client.post("/workouts/", json={"name": "Other Plan"})
            other_add = client.post(
                f"/workouts/{other_workout.json()['id']}/exercises",
                json={"exercise_id": ex_id},
            )
            other_report = client.post(
                "/social/report",
                json={
                    "content_type": "exercise",
                    "content_id": ex_id,
                    "reason": "Probe",
                },
            )
            other_avail = client.put(
                f"/social/exercises/{ex_id}/availability",
                json={"is_available": False},
            )

            self.assertEqual(other_list.json(), [])
            self.assertEqual(other_detail.status_code, 404)
            self.assertEqual(other_add.status_code, 404)
            self.assertEqual(other_report.status_code, 404)
            self.assertEqual(other_avail.status_code, 404)

            # Creator publishes a workout containing the custom exercise:
            # other user can see the exercise inside that published workout,
            # but created_by_id and is_flagged are hidden.
            self.user_id = creator_id
            creator_workout = client.post("/workouts/", json={"name": "Creator Plan"})
            cw_id = creator_workout.json()["id"]
            self.assertEqual(
                client.post(
                    f"/workouts/{cw_id}/exercises",
                    json={"exercise_id": ex_id},
                ).status_code,
                201,
            )
            self.assertEqual(
                client.post(f"/workouts/{cw_id}/publish").status_code, 200
            )
            stored_ex = self.session.get(Exercise, created_ex.json()["id"] if False else __import__("uuid").UUID(ex_id))
            stored_ex.is_flagged = True
            self.session.add(stored_ex)
            self.session.commit()

            self.user_id = other.id
            cw_exercises = client.get(f"/workouts/{cw_id}/exercises")
            self.assertEqual(cw_exercises.status_code, 200)
            self.assertEqual(len(cw_exercises.json()), 1)
            ex_in_workout = cw_exercises.json()[0]["exercise"]
            self.assertEqual(ex_in_workout["id"], ex_id)
            self.assertIsNone(ex_in_workout["created_by_id"])
            self.assertIsNone(ex_in_workout["is_flagged"])

            # Admin still sees all exercises and promotes it to official.
            self.user_id = admin.id
            admin_list = client.get("/social/admin/exercises")
            self.assertIn(ex_id, [e["id"] for e in admin_list.json()])
            promoted = client.post(f"/social/admin/exercises/{ex_id}/official")
            self.assertEqual(promoted.status_code, 200)

            # Now other user can see and use it, with created_by_id visible and is_flagged null.
            self.user_id = other.id
            after_list = client.get("/exercises/")
            after_detail = client.get(f"/exercises/{ex_id}")
            self.assertIn(ex_id, [e["id"] for e in after_list.json()])
            self.assertEqual(after_detail.status_code, 200)
            self.assertEqual(after_detail.json()["created_by_id"], str(creator_id))
            self.assertIsNone(after_detail.json()["is_flagged"])

    def test_v6_workout_read_hides_is_flagged_and_inaccessible_imported_from_id(self) -> None:
        owner_id = self.user_id
        other = self._create_other_user(
            email="importer@example.com", name="Importer"
        )

        with self.client() as client:
            created = client.post("/workouts/", json={"name": "Shared Plan"})
            orig_id = created.json()["id"]
            self.assertEqual(
                client.post(f"/workouts/{orig_id}/publish").status_code, 200
            )

            self.user_id = other.id
            imported = client.post(f"/workouts/{orig_id}/import")
            self.assertEqual(imported.status_code, 200)
            imported_id = imported.json()["id"]
            # Original is currently published -> imported_from_id is visible.
            self.assertEqual(imported.json()["imported_from_id"], orig_id)
            self.assertIsNone(imported.json()["is_flagged"])

            # Flag original and unpublish it.
            self.user_id = owner_id
            orig_workout = self.session.exec(
                select(Workout).where(Workout.id == __import__("uuid").UUID(orig_id))
            ).one()
            orig_workout.is_flagged = True
            self.session.add(orig_workout)
            self.session.commit()
            self.assertEqual(
                client.post(f"/workouts/{orig_id}/unpublish").status_code, 200
            )

            # Owner still sees own workout, but is_flagged must be null.
            owner_detail = client.get(f"/workouts/{orig_id}")
            self.assertIsNone(owner_detail.json()["is_flagged"])

            # Importer can no longer access original -> imported_from_id must be null.
            self.user_id = other.id
            imported_detail = client.get(f"/workouts/{imported_id}")
            self.assertEqual(imported_detail.status_code, 200)
            self.assertIsNone(imported_detail.json()["imported_from_id"])
            self.assertIsNone(imported_detail.json()["is_flagged"])
            # Make sure we didn't accidentally leak membership.
            self.assertEqual(
                self.session.exec(
                    select(UserWorkout).where(
                        UserWorkout.workout_id == __import__("uuid").UUID(orig_id),
                        UserWorkout.user_id == other.id,
                    )
                ).all(),
                [],
            )
