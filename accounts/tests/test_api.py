from django.contrib.auth import get_user_model
from django.test import override_settings
from django.urls import reverse
from rest_framework.test import APITestCase


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class AccountsAPITests(APITestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="alice", password="secret-password", age=25, occupation="Developer"
        )

    def test_registration_hashes_password_and_preserves_response(self):
        payload = dict(
            username="bob",
            password="other-secret",
            email="bob@example.com",
            age=30,
            occupation="Teacher",
        )
        response = self.client.post("/api/auth/register/", payload)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(
            set(response.json()), {"id", "username", "email", "age", "occupation"}
        )
        user = get_user_model().objects.get(username="bob")
        self.assertTrue(user.check_password(payload["password"]))
        self.assertNotEqual(user.password, payload["password"])

    def test_duplicate_username(self):
        response = self.client.post(
            "/api/auth/register/", {"username": "alice", "password": "secret"}
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("username", response.json())

    def test_login_refresh_logout(self):
        response = self.client.post(
            "/api/auth/login/", {"username": "alice", "password": "secret-password"}
        )
        self.assertEqual(response.status_code, 200)
        tokens = response.json()
        self.assertEqual(set(tokens), {"refresh", "access"})
        self.assertEqual(
            self.client.post(
                "/api/auth/login/refresh/", {"refresh": tokens["refresh"]}
            ).status_code,
            200,
        )
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")
        self.assertEqual(self.client.get("/api/auth/profile/").status_code, 200)
        self.assertEqual(
            self.client.post(
                "/api/auth/logout/", {"refresh_token": tokens["refresh"]}
            ).status_code,
            205,
        )
        self.assertEqual(
            self.client.post(
                "/api/auth/login/refresh/", {"refresh": tokens["refresh"]}
            ).status_code,
            401,
        )

    def test_invalid_login_and_logout(self):
        self.assertEqual(
            self.client.post(
                "/api/auth/login/", {"username": "alice", "password": "wrong"}
            ).status_code,
            401,
        )
        self.client.force_authenticate(self.user)
        self.assertEqual(self.client.post("/api/auth/logout/", {}).status_code, 400)
        self.assertEqual(
            self.client.post(
                "/api/auth/logout/", {"refresh_token": "invalid"}
            ).status_code,
            400,
        )

    def test_profile_get_and_partial_put_are_scoped_to_user(self):
        other = get_user_model().objects.create_user(username="other", age=60)
        self.client.force_authenticate(self.user)
        self.assertEqual(
            self.client.get(reverse("profile")).json(),
            dict(
                id=self.user.pk,
                username="alice",
                email="",
                age=25,
                occupation="Developer",
            ),
        )
        response = self.client.put(
            "/api/auth/profile/", {"age": 31, "username": "ignored"}, format="json"
        )
        self.assertEqual(response.json(), {"message": "Profile updated"})
        self.user.refresh_from_db()
        other.refresh_from_db()
        self.assertEqual(
            (self.user.age, self.user.occupation, self.user.username),
            (31, "Developer", "alice"),
        )
        self.assertEqual(other.age, 60)

    def test_protected_routes(self):
        for method, url in [
            ("get", "/api/auth/profile/"),
            ("put", "/api/auth/profile/"),
            ("post", "/api/auth/logout/"),
            ("post", "/api/predict/"),
            ("get", "/api/history/"),
            ("get", "/api/profile/personality/"),
            ("get", "/api/profile/personality/export/"),
        ]:
            with self.subTest(method=method, url=url):
                self.assertEqual(getattr(self.client, method)(url).status_code, 401)
