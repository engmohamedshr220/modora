from unittest.mock import patch

from django.test import Client, TestCase, override_settings

BASE = "/v1/identity/recovery"


@override_settings(ALLOWED_HOSTS=["example.com"], REGISTRATION_ORIGIN="https://example.com")
class RecoveryContractTests(TestCase):
    def setUp(self):
        self.client = Client(enforce_csrf_checks=True)
        self.token = self.client.get(
            "/v1/identity/sessions/csrf", secure=True, HTTP_HOST="example.com"
        ).json()["csrf_token"]
        self.service = patch("apps.identity.api.recovery_views.recovery_service")
        self.mock = self.service.start()
        self.addCleanup(self.service.stop)

    def post(self, path, body, **headers):
        return self.client.post(
            BASE + path,
            body,
            content_type="application/json",
            secure=True,
            **{
                "HTTP_HOST": "example.com",
                "HTTP_ORIGIN": "https://example.com",
                "HTTP_X_CSRFTOKEN": self.token,
                **headers,
            },
        )

    def test_success_envelopes(self):
        for locale in ("en", "ar"):
            response = self.post(
                "/request", {"email": "person@example.com"}, HTTP_ACCEPT_LANGUAGE=locale
            )
            self.assertEqual(response.status_code, 202)
            self.assertEqual(response.json(), {"status": "accepted"})
            self.assertEqual(response["Cache-Control"], "no-store")
            self.assertIn("Cookie", response["Vary"])
            self.assertIn("Modora-Request-Id", response)
            self.assertNotIn("modora_session", response.cookies)
            response = self.post(
                "/complete",
                {
                    "email": "person@example.com",
                    "code": "",
                    "password": "a",
                    "password_confirmation": "a",
                },
                HTTP_ACCEPT_LANGUAGE=locale,
            )
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json(), {"status": "password_reset"})
            self.assertNotIn("modora_session", response.cookies)

    def test_guard_and_parser(self):
        for headers in (
            {"HTTP_ORIGIN": "https://other.example"},
            {"HTTP_X_CSRFTOKEN": ""},
            {"HTTP_AUTHORIZATION": "Bearer synthetic"},
            {"HTTP_MODORA_WORKSPACE": "x"},
        ):
            self.assertEqual(
                self.post("/request", {"email": "a@example.com"}, **headers).status_code, 403
            )
        for body in (
            '{"email":"a","email":"b"}',
            '{"email":4}',
            '{"email":"a","extra":"b"}',
            b"\xff",
        ):
            response = self.post("/request", body)
            self.assertEqual(response.status_code, 400)
            self.assertEqual(response["Content-Type"], "application/problem+json")
        self.assertEqual(self.post("/request?x=1", {"email": "a"}).status_code, 400)
        self.assertEqual(self.post("/request", b"x" * 8193).status_code, 413)
        response = self.client.get(BASE + "/request", secure=True, HTTP_HOST="example.com")
        self.assertEqual(response.status_code, 405)
        self.assertEqual(response["Allow"], "POST")
        response = self.client.post(
            BASE + "/request",
            "x",
            content_type="text/plain",
            secure=True,
            HTTP_HOST="example.com",
            HTTP_ORIGIN="https://example.com",
            HTTP_X_CSRFTOKEN=self.token,
        )
        self.assertEqual(response.status_code, 415)

    def test_resend_uses_same_acknowledgement_and_retry(self):
        from apps.identity.application.ports import RateLimited

        for locale in ("en", "ar"):
            first = self.post(
                "/request", {"email": "person@example.com"}, HTTP_ACCEPT_LANGUAGE=locale
            )
            replacement = self.post(
                "/resend", {"email": "person@example.com"}, HTTP_ACCEPT_LANGUAGE=locale
            )
            self.assertEqual(first.json(), replacement.json())
            self.mock.return_value.issue.side_effect = RateLimited(42)
            limited = self.post(
                "/resend", {"email": "person@example.com"}, HTTP_ACCEPT_LANGUAGE=locale
            )
            self.assertEqual(limited.status_code, 429)
            self.assertEqual(limited["Retry-After"], "42")
            self.mock.return_value.issue.side_effect = None
