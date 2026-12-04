from tests.api_test_case import ApiTestCase


class WorkoutSessionLifecycleTests(ApiTestCase):
    def test_workout_to_ended_session_journey(self) -> None:
        with self.client() as client:
            exercise_response = client.post(
                "/exercises/",
                json={
                    "name": "API Exercise",
                    "muscle_group": "Chest",
                    "equipment": "Barbell",
                },
            )
            self.assertEqual(exercise_response.status_code, 201)
            exercise_id = exercise_response.json()["id"]

            workout_response = client.post(
                "/workouts/",
                json={"name": "API Workout"},
            )
            self.assertEqual(workout_response.status_code, 201)
            workout_id = workout_response.json()["id"]

            exercise_link = client.post(
                f"/workouts/{workout_id}/exercises",
                json={"exercise_id": exercise_id},
            )
            self.assertEqual(exercise_link.status_code, 201)

            session_response = client.post(
                "/workout-sessions/",
                json={"workout_id": workout_id},
            )
            self.assertEqual(session_response.status_code, 201)
            session_data = session_response.json()
            workout_session_id = session_data["id"]
            self.assertIsNotNone(session_data["date"])
            self.assertIsNone(session_data["ended_at"])
            self.assertEqual(session_data["workout_id"], workout_id)
            self.assertEqual(session_data["workout_name"], "API Workout")

            sessions = client.get("/workout-sessions/")
            session_detail = client.get(
                f"/workout-sessions/{workout_session_id}"
            )
            self.assertEqual(sessions.status_code, 200)
            self.assertEqual(
                [item["id"] for item in sessions.json()],
                [workout_session_id],
            )
            self.assertEqual(session_detail.status_code, 200)
            self.assertEqual(session_detail.json()["id"], workout_session_id)

            payload = {
                "exercise_id": exercise_id,
                "reps": 8,
                "weight": 40,
            }
            first = client.post(
                f"/workout-sessions/{workout_session_id}/logs",
                json=payload,
            )
            second = client.post(
                f"/workout-sessions/{workout_session_id}/logs",
                json=payload,
            )
            self.assertEqual(first.status_code, 201)
            self.assertEqual(second.status_code, 201)
            first_log_id = first.json()["id"]
            second_log_id = second.json()["id"]
            self.assertNotEqual(first_log_id, second_log_id)

            updated = client.patch(
                f"/workout-sessions/{workout_session_id}/logs/{first_log_id}",
                json={"reps": 10},
            )
            self.assertEqual(updated.status_code, 200)
            self.assertEqual(updated.json()["reps"], 10)

            deleted_log = client.delete(
                f"/workout-sessions/{workout_session_id}/logs/{first_log_id}"
            )
            self.assertEqual(deleted_log.status_code, 204)
            logs = client.get(
                f"/workout-sessions/{workout_session_id}/logs"
            )
            self.assertEqual(logs.status_code, 200)
            self.assertEqual([item["id"] for item in logs.json()], [second_log_id])

            ended = client.post(
                f"/workout-sessions/{workout_session_id}/end"
            )
            self.assertEqual(ended.status_code, 200)
            ended_at = ended.json()["ended_at"]
            self.assertIsNotNone(ended_at)

            repeated_end = client.post(
                f"/workout-sessions/{workout_session_id}/end"
            )
            self.assertEqual(repeated_end.status_code, 200)
            self.assertEqual(repeated_end.json()["ended_at"], ended_at)

            rejected_log = client.post(
                f"/workout-sessions/{workout_session_id}/logs",
                json=payload,
            )
            self.assertEqual(rejected_log.status_code, 409)

            deleted_session = client.delete(
                f"/workout-sessions/{workout_session_id}"
            )
            self.assertEqual(deleted_session.status_code, 204)
            missing_session = client.get(
                f"/workout-sessions/{workout_session_id}"
            )

        self.assertEqual(missing_session.status_code, 404)
