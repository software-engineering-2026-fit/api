from app.models import User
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
