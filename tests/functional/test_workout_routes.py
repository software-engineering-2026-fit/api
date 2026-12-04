from app.models import Exercise
from tests.api_test_case import ApiTestCase


class WorkoutRouteTests(ApiTestCase):
    def test_create_workout_and_manage_its_exercises(self) -> None:
        exercise = Exercise(
            name="Bench Press",
            muscle_group="Chest",
            equipment="Barbell",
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
        self.assertEqual(detail.json()["name"], "Upper Body")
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
