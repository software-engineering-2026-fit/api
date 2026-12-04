from tests.api_test_case import ApiTestCase


class ExerciseRouteTests(ApiTestCase):
    def test_create_filter_and_read_exercise_routes(self) -> None:
        payload = {
            "name": "Front Squat",
            "description": "Keep the torso upright",
            "muscle_group": "Legs",
            "equipment": "Barbell",
        }

        with self.client() as client:
            created = client.post("/exercises/", json=payload)
            self.assertEqual(created.status_code, 201)
            exercise_id = created.json()["id"]

            results = client.get(
                "/exercises/",
                params={
                    "q": "squat",
                    "muscle_group": "Legs",
                    "equipment": "Barbell",
                },
            )
            detail = client.get(f"/exercises/{exercise_id}")

        self.assertEqual([item["name"] for item in results.json()], ["Front Squat"])
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail.json()["id"], exercise_id)
        self.assertEqual(detail.json()["description"], payload["description"])
