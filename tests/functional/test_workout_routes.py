from datetime import datetime
from uuid import UUID

from sqlmodel import select

from app.models import (
    Exercise,
    User,
    UserWorkout,
    Workout,
    WorkoutExercise,
    WorkoutSession,
    WorkoutSessionLog,
)
from tests.api_test_case import ApiTestCase


class WorkoutRouteTests(ApiTestCase):
    def test_create_workout_and_manage_its_exercises(self) -> None:
        exercise = Exercise(
            name="Bench Press",
            muscle_group="Chest",
            equipment="Barbell",
            is_official=True,
        )
        self.session.add(exercise)
        self.session.commit()
        exercise_id = exercise.id

        with self.client() as client:
            created = client.post(
                "/workouts/",
                json={
                    "name": "Upper Body",
                    "description": "Strength session",
                },
            )
            self.assertEqual(created.status_code, 201)
            workout_id = created.json()["id"]

            workouts = client.get("/workouts/")
            detail = client.get(f"/workouts/{workout_id}")
            members = client.get(f"/workouts/{workout_id}/users")
            empty_exercises = client.get(f"/workouts/{workout_id}/exercises")
            added_exercise = client.post(
                f"/workouts/{workout_id}/exercises",
                json={
                    "exercise_id": str(exercise_id),
                    "description": "3 sets of 8",
                },
            )
            workout_exercises = client.get(
                f"/workouts/{workout_id}/exercises"
            )
            removed_exercise = client.delete(
                f"/workouts/{workout_id}/exercises/{exercise_id}"
            )

        self.assertEqual([item["id"] for item in workouts.json()], [workout_id])
        self.assertTrue(workouts.json()[0]["is_owner"])
        self.assertEqual(detail.json()["name"], "Upper Body")
        self.assertTrue(detail.json()["is_owner"])
        self.assertEqual(detail.json()["creator_name"], "API Test")
        self.assertFalse(detail.json()["share_enabled"])
        self.assertIsNone(detail.json()["published_at"])
        self.assertEqual(len(members.json()), 1)
        self.assertTrue(members.json()[0]["owner"])
        self.assertEqual(empty_exercises.json(), [])
        self.assertEqual(added_exercise.status_code, 201)
        self.assertEqual(
            workout_exercises.json()[0]["exercise"]["id"],
            str(exercise_id),
        )
        self.assertEqual(
            workout_exercises.json()[0]["description"],
            "3 sets of 8",
        )
        self.assertEqual(removed_exercise.status_code, 204)

    def test_update_and_delete_owned_workout(self) -> None:
        with self.client() as client:
            created = client.post(
                "/workouts/",
                json={"name": "Original workout", "description": "Original"},
            )
            workout_id = created.json()["id"]
            original_share = client.put(
                f"/workouts/{workout_id}/share-code",
                json={"enabled": True},
            )

            updated = client.patch(
                f"/workouts/{workout_id}",
                json={"name": "Updated workout", "description": "Updated"},
            )
            updated_share = client.get(f"/workouts/{workout_id}/share-code")
            deleted = client.delete(f"/workouts/{workout_id}")

        self.assertEqual(created.status_code, 201)
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.json()["name"], "Updated workout")
        self.assertEqual(updated.json()["description"], "Updated")
        self.assertNotEqual(
            updated_share.json()["share_code"],
            original_share.json()["share_code"],
        )
        self.assertEqual(deleted.status_code, 204)

    def test_share_code_imports_workout_for_another_user(self) -> None:
        exercise = Exercise(
            name="Imported Squat",
            muscle_group="Legs",
            equipment="Barbell",
            is_official=True,
        )
        self.session.add(exercise)
        self.session.commit()
        exercise_id = exercise.id
        original_user_id = self.user_id

        with self.client() as client:
            created = client.post(
                "/workouts/",
                json={"name": "Shared by code", "description": "Reusable plan"},
            )
            workout_id = created.json()["id"]
            client.post(
                f"/workouts/{workout_id}/exercises",
                json={
                    "exercise_id": str(exercise_id),
                    "description": "3 sets of 5",
                },
            )
            initial_status = client.get(f"/workouts/{workout_id}/share-code")
            enabled = client.put(
                f"/workouts/{workout_id}/share-code",
                json={"enabled": True},
            )
            generated_again = client.get(f"/workouts/{workout_id}/share-code")
            disabled = client.put(
                f"/workouts/{workout_id}/share-code",
                json={"enabled": False},
            )
            disabled_detail = client.get(f"/workouts/{workout_id}")
            reenabled = client.put(
                f"/workouts/{workout_id}/share-code",
                json={"enabled": True},
            )

            other_user = User(
                email="share-code-user@example.com",
                name="Share Code User",
                hashed_password="hash",
            )
            self.session.add(other_user)
            self.session.commit()
            self.user_id = other_user.id

            imported = client.post(
                "/workouts/import",
                json={"share_code": enabled.json()["share_code"].lower()},
            )
            imported_again = client.post(
                "/workouts/import",
                json={"share_code": enabled.json()["share_code"]},
            )
            workouts = client.get("/workouts/")
            imported_exercises = client.get(
                f"/workouts/{imported.json()['id']}/exercises"
            )
            original_detail = client.get(f"/workouts/{workout_id}")
            published_list = client.get("/workouts/published")
            author_profile = client.get(f"/users/{original_user_id}/profile")
            unauthorized_code = client.post(f"/workouts/{workout_id}/share-code")

        share_code = enabled.json()["share_code"]
        self.assertRegex(share_code, r"^[A-Z0-9]{6}$")
        self.assertFalse(initial_status.json()["enabled"])
        self.assertIsNone(initial_status.json()["share_code"])
        self.assertTrue(enabled.json()["enabled"])
        self.assertEqual(generated_again.json()["share_code"], share_code)
        self.assertFalse(disabled.json()["enabled"])
        self.assertIsNone(disabled.json()["share_code"])
        self.assertFalse(disabled_detail.json()["is_published"])
        self.assertFalse(disabled_detail.json()["share_enabled"])
        self.assertIsNone(disabled_detail.json()["published_at"])
        self.assertEqual(reenabled.json()["share_code"], share_code)
        self.assertEqual(imported.status_code, 200, imported.text)
        self.assertEqual(imported_again.status_code, 200, imported_again.text)
        imported_workout = imported.json()
        self.assertNotEqual(imported_workout["id"], workout_id)
        self.assertTrue(imported_workout["is_owner"])
        self.assertEqual(imported_workout["created_by_id"], str(other_user.id))
        self.assertEqual(imported_workout["name"], "Shared by code")
        self.assertEqual(imported_workout["description"], "Reusable plan")
        self.assertEqual(imported_workout["creator_name"], "Share Code User")
        self.assertEqual(imported_workout["exercise_names"], ["Imported Squat"])
        self.assertEqual(imported_workout["imported_from_id"], workout_id)
        self.assertNotEqual(imported_again.json()["id"], imported_workout["id"])
        self.assertEqual(imported_again.json()["imported_from_id"], workout_id)
        self.assertEqual(
            {item["id"] for item in workouts.json()},
            {imported_workout["id"], imported_again.json()["id"]},
        )
        self.assertEqual(len(imported_exercises.json()), 1)
        self.assertEqual(
            imported_exercises.json()[0]["exercise"]["id"],
            str(exercise_id),
        )
        self.assertEqual(imported_exercises.json()[0]["description"], "3 sets of 5")
        self.assertFalse(imported_workout["is_published"])
        self.assertEqual(original_detail.status_code, 200, original_detail.text)
        self.assertFalse(original_detail.json()["is_owner"])
        self.assertTrue(original_detail.json()["is_published"])
        self.assertIsInstance(
            datetime.fromisoformat(original_detail.json()["published_at"]),
            datetime,
        )
        published_ids = [item["id"] for item in published_list.json()]
        self.assertIn(workout_id, published_ids)
        self.assertNotIn(imported_workout["id"], published_ids)
        self.assertIn(
            workout_id,
            [
                item["id"]
                for item in author_profile.json()["published_workouts"]
            ],
        )
        self.assertEqual(unauthorized_code.status_code, 403)
        self.session.expire_all()
        original_memberships = self.session.exec(
            select(UserWorkout).where(UserWorkout.workout_id == UUID(workout_id))
        ).all()
        self.assertEqual(
            [(link.user_id, link.owner) for link in original_memberships],
            [(original_user_id, True)],
        )

    def test_import_published_workout_by_id(self) -> None:
        exercise = Exercise(
            name="Imported Press",
            muscle_group="Chest",
            equipment="Barbell",
            is_official=True,
        )
        self.session.add(exercise)
        self.session.commit()
        exercise_id = exercise.id
        original_user_id = self.user_id

        with self.client() as client:
            private_workout = client.post(
                "/workouts/",
                json={"name": "Private plan"},
            )
            created = client.post(
                "/workouts/",
                json={"name": "Published plan", "description": "Import by id"},
            )
            workout_id = created.json()["id"]
            client.post(
                f"/workouts/{workout_id}/exercises",
                json={
                    "exercise_id": str(exercise_id),
                    "description": "4 sets of 8",
                },
            )
            client.put(
                f"/workouts/{workout_id}/share-code",
                json={"enabled": True},
            )

            other_user = User(
                email="import-by-id@example.com",
                name="Import By Id",
                hashed_password="hash",
            )
            self.session.add(other_user)
            self.session.commit()
            self.user_id = other_user.id

            published_detail = client.get(f"/workouts/{workout_id}")
            private_import = client.post(
                f"/workouts/{private_workout.json()['id']}/import"
            )
            imported = client.post(f"/workouts/{workout_id}/import")
            original_after_import = client.get(f"/workouts/{workout_id}")
            own_workouts = client.get("/workouts/")
            imported_exercises = client.get(
                f"/workouts/{imported.json()['id']}/exercises"
            )

        self.assertEqual(published_detail.status_code, 200, published_detail.text)
        self.assertFalse(published_detail.json()["is_owner"])
        self.assertFalse(published_detail.json()["is_member"])
        self.assertEqual(private_import.status_code, 404)
        self.assertEqual(imported.status_code, 200, imported.text)
        imported_workout = imported.json()
        self.assertNotEqual(imported_workout["id"], workout_id)
        self.assertEqual(imported_workout["imported_from_id"], workout_id)
        self.assertEqual(imported_workout["created_by_id"], str(other_user.id))
        self.assertEqual(imported_workout["name"], "Published plan")
        self.assertEqual(imported_workout["description"], "Import by id")
        self.assertTrue(imported_workout["is_owner"])
        self.assertTrue(imported_workout["is_member"])
        self.assertFalse(imported_workout["is_published"])
        self.assertEqual(imported_workout["exercise_names"], ["Imported Press"])
        self.assertFalse(original_after_import.json()["is_member"])
        self.assertEqual(
            [item["id"] for item in own_workouts.json()],
            [imported_workout["id"]],
        )
        self.assertEqual(len(imported_exercises.json()), 1)
        self.assertEqual(
            imported_exercises.json()[0]["exercise"]["id"],
            str(exercise_id),
        )
        self.assertEqual(imported_exercises.json()[0]["description"], "4 sets of 8")
        self.session.expire_all()
        original_memberships = self.session.exec(
            select(UserWorkout).where(UserWorkout.workout_id == UUID(workout_id))
        ).all()
        self.assertEqual(
            [(link.user_id, link.owner) for link in original_memberships],
            [(original_user_id, True)],
        )

    def test_cannot_report_owned_workout(self) -> None:
        with self.client() as client:
            created = client.post(
                "/workouts/",
                json={"name": "My workout", "description": "Test"},
            )
            workout_id = created.json()["id"]
            reported = client.post(
                "/social/report",
                json={
                    "content_type": "workout",
                    "content_id": workout_id,
                    "reason": "Needs moderator review",
                },
            )

        self.assertEqual(created.status_code, 201)
        self.assertEqual(reported.status_code, 403)

    def test_admin_dashboard_management_endpoints(self) -> None:
        self.user.is_admin = True
        self.session.add(self.user)
        other_user = User(
            email="admin-target@example.com",
            name="Admin Target",
            hashed_password="hash",
        )
        self.session.add(other_user)
        self.session.commit()
        other_user_id = other_user.id

        with self.client() as client:
            exercise = client.post(
                "/social/admin/exercises",
                json={
                    "name": "Admin squat",
                    "description": "Controlled squat",
                    "muscle_group": "Legs",
                    "equipment": "Barbell",
                },
            )
            updated_exercise = client.patch(
                f"/social/admin/exercises/{exercise.json()['id']}",
                json={
                    "name": "Admin squat",
                    "description": "Updated instructions",
                    "muscle_group": "Legs",
                    "equipment": "Barbell",
                },
            )
            official_exercises = client.get("/social/admin/exercises")
            created_workout = client.post(
                "/social/admin/workouts",
                json={
                    "name": "Admin strength plan",
                    "description": "Official plan",
                    "exercise_ids": [exercise.json()["id"]],
                },
            )
            workout_id = created_workout.json()["id"]
            original_share = client.put(
                f"/workouts/{workout_id}/share-code",
                json={"enabled": True},
            )
            updated_workout = client.patch(
                f"/social/admin/workouts/{workout_id}",
                json={
                    "name": "Admin strength plan revised",
                    "description": "Updated official plan",
                    "exercise_ids": [],
                },
            )
            updated_share = client.get(f"/workouts/{workout_id}/share-code")
            official_workouts = client.get("/social/admin/workouts")
            reported = client.post(
                "/social/report",
                json={
                    "content_type": "user",
                    "content_id": str(other_user_id),
                    "reason": "Needs a review",
                },
            )
            reports = client.get("/social/admin/reports")
            report_id = reports.json()[0]["id"]
            in_review = client.put(
                f"/social/admin/reports/{report_id}/status",
                json={"status": "in_review"},
            )
            user_list = client.get("/social/admin/users")
            resolved = client.put(
                f"/social/admin/reports/{report_id}/status",
                json={"status": "resolved"},
            )
            missing_ban_reason = client.post(
                f"/social/admin/users/{other_user_id}/ban",
                json={"banned": True},
            )
            banned = client.post(
                f"/social/admin/users/{other_user_id}/ban",
                json={"banned": True, "reason": "Repeated abuse"},
            )
            self_ban = client.post(
                f"/social/admin/users/{self.user_id}/ban",
                json={"banned": True, "reason": "Self test"},
            )
            updated_users = client.get("/social/admin/users")

        self.assertEqual(exercise.status_code, 201, exercise.text)
        self.assertTrue(exercise.json()["is_official"])
        self.assertEqual(updated_exercise.status_code, 200, updated_exercise.text)
        self.assertEqual(updated_exercise.json()["description"], "Updated instructions")
        self.assertEqual(len(official_exercises.json()), 1)
        self.assertEqual(created_workout.status_code, 201, created_workout.text)
        self.assertEqual(created_workout.json()["exercise_names"], ["Admin squat"])
        self.assertEqual(updated_workout.status_code, 200, updated_workout.text)
        self.assertEqual(updated_workout.json()["name"], "Admin strength plan revised")
        self.assertEqual(updated_workout.json()["exercise_names"], [])
        self.assertNotEqual(
            updated_share.json()["share_code"],
            original_share.json()["share_code"],
        )
        self.assertEqual(official_workouts.json()[0]["id"], workout_id)
        self.assertEqual(reported.status_code, 200, reported.text)
        self.assertEqual(reports.json()[0]["content_title"], "Admin Target")
        self.assertEqual(reports.json()[0]["status"], "new")
        self.assertEqual(in_review.json()["status"], "in_review")
        self.assertEqual(resolved.json()["status"], "resolved")
        target_before_ban = next(
            item for item in user_list.json() if item["id"] == str(other_user_id)
        )
        target_after_ban = next(
            item for item in updated_users.json() if item["id"] == str(other_user_id)
        )
        self.assertEqual(target_before_ban["report_count"], 1)
        self.assertEqual(missing_ban_reason.status_code, 422)
        self.assertEqual(banned.status_code, 200, banned.text)
        self.assertEqual(self_ban.status_code, 400)
        self.assertTrue(target_after_ban["is_banned"])
        self.assertEqual(target_after_ban["ban_reason"], "Repeated abuse")
        self.assertEqual(target_after_ban["report_count"], 0)

    def test_admin_dashboard_requires_admin_access(self) -> None:
        with self.client() as client:
            reports = client.get("/social/admin/reports")
            users = client.get("/social/admin/users")
            workouts = client.get("/social/admin/workouts")
            exercises = client.get("/social/admin/exercises")
            delete_workout = client.delete(
                "/social/admin/workouts/00000000-0000-0000-0000-000000000000"
            )
            delete_exercise = client.delete(
                "/social/admin/exercises/00000000-0000-0000-0000-000000000000"
            )

        self.assertEqual(reports.status_code, 403)
        self.assertEqual(users.status_code, 403)
        self.assertEqual(workouts.status_code, 403)
        self.assertEqual(exercises.status_code, 403)
        self.assertEqual(delete_workout.status_code, 403)
        self.assertEqual(delete_exercise.status_code, 403)

    def test_admin_moderates_flagged_content_and_promotes(self) -> None:
        self.user.is_admin = True
        self.session.add(self.user)
        self.session.commit()

        with self.client() as client:
            community_exercise = client.post(
                "/exercises/",
                json={"name": "Community curl"},
            )
            exercise_id = community_exercise.json()["id"]
            promoted = client.post(
                f"/social/admin/exercises/{exercise_id}/official"
            )
            community_workout = client.post(
                "/workouts/",
                json={"name": "Community plan"},
            )
            workout_id = community_workout.json()["id"]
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
                json={"exercise_id": exercise_id, "reps": 8},
            )
            client.post(f"/workout-sessions/{session_id}/end")

            stored_workout = self.session.get(Workout, UUID(workout_id))
            stored_exercise = self.session.get(Exercise, UUID(exercise_id))
            stored_workout.is_flagged = True
            stored_exercise.is_flagged = True
            self.session.add(stored_workout)
            self.session.add(stored_exercise)
            self.session.commit()

            listed_workouts = client.get("/social/admin/workouts")
            deleted_workout = client.delete(
                f"/social/admin/workouts/{workout_id}"
            )
            deleted_exercise = client.delete(
                f"/social/admin/exercises/{exercise_id}"
            )

        self.assertEqual(promoted.status_code, 200, promoted.text)
        self.assertEqual(listed_workouts.status_code, 200, listed_workouts.text)
        listed = next(
            item for item in listed_workouts.json() if item["id"] == workout_id
        )
        self.assertFalse(listed["is_official"])
        self.assertTrue(listed["is_flagged"])
        self.assertEqual(deleted_workout.status_code, 204, deleted_workout.text)
        self.assertEqual(deleted_exercise.status_code, 204, deleted_exercise.text)
        self.session.expire_all()
        self.assertIsNone(self.session.get(Workout, UUID(workout_id)))
        preserved_session = self.session.get(WorkoutSession, UUID(session_id))
        self.assertIsNotNone(preserved_session)
        self.assertEqual(preserved_session.workout_name_snapshot, "Community plan")
        self.assertIsNone(self.session.get(Exercise, UUID(exercise_id)))
        self.assertEqual(
            self.session.exec(select(WorkoutSessionLog)).all(),
            [],
        )
        self.assertEqual(
            self.session.exec(select(WorkoutExercise)).all(),
            [],
        )

    def test_social_page_data_endpoints(self) -> None:
        with self.client() as client:
            exercise = client.post(
                "/exercises/",
                json={"name": "Social exercise"},
            )
            workout = client.post(
                "/workouts/",
                json={"name": "Published workout"},
            )
            client.post(
                f"/workouts/{workout.json()['id']}/exercises",
                json={"exercise_id": exercise.json()["id"]},
            )
            self.assertEqual(workout.status_code, 201)
            published = client.post(f"/workouts/{workout.json()['id']}/publish")
            published_again = client.post(
                f"/workouts/{workout.json()['id']}/publish"
            )
            published_list = client.get("/workouts/published")
            user_list = client.get("/users/")

        self.assertEqual(published.status_code, 200, published.text)
        self.assertTrue(published.json()["is_published"])
        published_at = published.json()["published_at"]
        self.assertIsInstance(datetime.fromisoformat(published_at), datetime)
        self.assertEqual(published_again.json()["published_at"], published_at)
        self.assertEqual(published_list.status_code, 200, published_list.text)
        self.assertEqual(published_list.json()[0]["id"], workout.json()["id"])
        self.assertTrue(published_list.json()[0]["share_enabled"])
        self.assertEqual(published_list.json()[0]["published_at"], published_at)
        self.assertTrue(published_list.json()[0]["is_owner"])
        self.assertEqual(published_list.json()[0]["creator_name"], "API Test")
        self.assertEqual(published_list.json()[0]["exercise_names"], ["Social exercise"])
        self.assertEqual(user_list.status_code, 200, user_list.text)

    def test_publish_and_unpublish_toggle_sharing_for_owner(self) -> None:
        original_user_id = self.user_id
        with self.client() as client:
            workout = client.post(
                "/workouts/",
                json={"name": "Toggle publication"},
            )
            workout_id = workout.json()["id"]
            published = client.post(f"/workouts/{workout_id}/publish")
            share_status = client.get(f"/workouts/{workout_id}/share-code")
            published_list = client.get("/workouts/published")
            unpublished = client.post(f"/workouts/{workout_id}/unpublish")
            share_after = client.get(f"/workouts/{workout_id}/share-code")
            published_list_after = client.get("/workouts/published")
            profile_after = client.get(f"/users/{original_user_id}/profile")

            other_user = User(
                email="unpublish-other@example.com",
                name="Unpublish Other",
                hashed_password="hash",
            )
            self.session.add(other_user)
            self.session.commit()
            self.user_id = other_user.id
            forbidden = client.post(f"/workouts/{workout_id}/unpublish")

        self.assertEqual(published.status_code, 200, published.text)
        self.assertTrue(published.json()["is_published"])
        self.assertIsNotNone(published.json()["published_at"])
        self.assertTrue(share_status.json()["enabled"])
        self.assertRegex(share_status.json()["share_code"], r"^[A-Z0-9]{6}$")
        self.assertIn(workout_id, [item["id"] for item in published_list.json()])

        self.assertEqual(unpublished.status_code, 200, unpublished.text)
        self.assertFalse(unpublished.json()["is_published"])
        self.assertIsNone(unpublished.json()["published_at"])
        self.assertFalse(share_after.json()["enabled"])
        self.assertIsNone(share_after.json()["share_code"])
        self.assertNotIn(
            workout_id,
            [item["id"] for item in published_list_after.json()],
        )
        self.assertNotIn(
            workout_id,
            [item["id"] for item in profile_after.json()["published_workouts"]],
        )
        self.assertEqual(forbidden.status_code, 403)

    def test_user_profile_shows_published_workouts_and_ratings(self) -> None:
        original_user_id = self.user_id
        with self.client() as client:
            published = client.post(
                "/workouts/",
                json={"name": "Profile workout"},
            )
            published_id = published.json()["id"]
            draft = client.post(
                "/workouts/",
                json={"name": "Private draft"},
            )
            client.post(f"/workouts/{published_id}/publish")

            other_user = User(
                email="profile-viewer@example.com",
                name="Profile Viewer",
                hashed_password="hash",
            )
            self.session.add(other_user)
            self.session.commit()
            self.user_id = other_user.id

            author_profile = client.get(f"/users/{original_user_id}/profile")
            viewer_profile = client.get(f"/users/{other_user.id}/profile")
            rated = client.post(
                f"/social/workouts/{published_id}/rate",
                json={"rating": 5},
            )
            viewer_profile_after_rating = client.get(
                f"/users/{other_user.id}/profile"
            )
            missing_profile = client.get(
                "/users/00000000-0000-0000-0000-000000000000/profile"
            )

        self.assertEqual(author_profile.status_code, 200, author_profile.text)
        self.assertEqual(author_profile.json()["name"], "API Test")
        self.assertNotIn("email", author_profile.json())
        self.assertEqual(
            [item["id"] for item in author_profile.json()["published_workouts"]],
            [published_id],
        )
        self.assertEqual(
            author_profile.json()["published_workouts"][0]["created_by_id"],
            str(original_user_id),
        )
        self.assertNotIn(
            draft.json()["id"],
            [item["id"] for item in author_profile.json()["published_workouts"]],
        )
        self.assertEqual(viewer_profile.json()["published_workouts"], [])
        self.assertEqual(viewer_profile.json()["ratings"], [])
        self.assertEqual(rated.status_code, 200, rated.text)
        self.assertEqual(
            viewer_profile_after_rating.json()["ratings"],
            [
                {
                    "workout_id": published_id,
                    "workout_name": "Profile workout",
                    "rating": 5,
                    "creator_name": "API Test",
                }
            ],
        )
        self.assertEqual(missing_profile.status_code, 404)

    def test_published_workout_is_viewable_and_loggable_by_another_user(self) -> None:
        with self.client() as client:
            workout = client.post(
                "/workouts/",
                json={"name": "Public workout"},
            )
            workout_id = workout.json()["id"]
            published = client.post(f"/workouts/{workout_id}/publish")

            other_user = User(
                email="another-user@example.com",
                name="Another User",
                hashed_password="hash",
            )
            self.session.add(other_user)
            self.session.commit()
            self.user_id = other_user.id

            detail = client.get(f"/workouts/{workout_id}")
            exercises = client.get(f"/workouts/{workout_id}/exercises")
            workout_session = client.post(
                "/workout-sessions/",
                json={"workout_id": workout_id},
            )

        self.assertEqual(published.status_code, 200)
        self.assertEqual(detail.status_code, 200, detail.text)
        self.assertFalse(detail.json()["is_owner"])
        self.assertEqual(exercises.status_code, 200, exercises.text)
        self.assertEqual(workout_session.status_code, 201, workout_session.text)
