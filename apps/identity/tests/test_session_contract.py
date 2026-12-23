from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.sessions.models import Session
from django.test import Client, TestCase, override_settings
from django.utils import timezone

from apps.identity.application.ports import Admission, DependencyUnavailable
from apps.identity.models import PlatformAccount, PlatformSession

BASE = "/v1/identity/sessions"
PASSWORD = "  a long uncommon phrase 123  "  # noqa: S105


class AllowAdmission:
    def admit(self, operation, source, address):
        return Admission(True)


@override_settings(
    ALLOWED_HOSTS=["example.com", "localhost"],
    REGISTRATION_ORIGIN="https://example.com",
    PLATFORM_SESSION_ALLOW_LOOPBACK_HTTP=False,
    SESSION_COOKIE_SECURE=True,
    CSRF_COOKIE_SECURE=True,
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)
class SessionContractTests(TestCase):
    def setUp(self):
        self.client = Client(enforce_csrf_checks=True)
        self.user = get_user_model().objects.create_user(username="synthetic", password=PASSWORD)
        now = timezone.now()
        self.account = PlatformAccount.objects.create(
            credential=self.user,
            email="Person@example.com",
            canonical_email="person@example.com",
            verified_at=now,
            created_at=now,
            updated_at=now,
        )
        self.admission = patch(
            "apps.identity.bootstrap.configured_session_admission", return_value=AllowAdmission()
        )
        self.admission.start()
        self.addCleanup(self.admission.stop)

    def get(self, path, **headers):
        return self.client.get(BASE + path, secure=True, HTTP_HOST="example.com", **headers)

    def post(self, path, data, token=None, **headers):
        options = {"HTTP_HOST": "example.com", "HTTP_ORIGIN": "https://example.com", **headers}
        if token:
            options["HTTP_X_CSRFTOKEN"] = token
        return self.client.post(
            BASE + path, data, content_type="application/json", secure=True, **options
        )

    def token(self):
        response = self.get("/csrf")
        self.assertEqual(response.status_code, 200)
        return response.json()["csrf_token"]

    def login(self, email="PERSON@example.com", password=PASSWORD):
        return self.post("", {"email": email, "password": password}, self.token())

    def test_login_and_passive_current(self):
        token = self.token()
        old_csrf = self.client.cookies["csrftoken"].value
        response = self.post("", {"email": "PERSON@example.com", "password": PASSWORD}, token)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json(), {"status": "signed_in"})
        cookie = response.cookies["modora_session"]
        self.assertEqual(len(cookie.value), 43)
        self.assertTrue(cookie["secure"])
        self.assertTrue(cookie["httponly"])
        self.assertEqual(cookie["samesite"], "Lax")
        self.assertEqual(cookie["path"], "/")
        self.assertFalse(cookie["domain"])
        self.assertNotEqual(old_csrf, self.client.cookies["csrftoken"].value)
        row = PlatformSession.objects.get()
        self.assertEqual(len(row.token_digest), 64)
        self.assertNotEqual(row.token_digest, cookie.value)
        current = self.get("/current")
        self.assertEqual(current.status_code, 200)
        self.assertEqual(
            set(current.json()),
            {"account", "idle_expires_at", "absolute_expires_at", "server_time"},
        )
        self.assertEqual(current.json()["account"], {"email": self.account.email})
        self.assertEqual(current["Cache-Control"], "no-store")
        self.assertIn("Modora-Request-Id", current)
        self.assertIn("Cookie", current["Vary"])
        self.assertEqual(self.login().status_code, 409)
        self.assertEqual(PlatformSession.objects.count(), 1)
        self.assertEqual(Session.objects.count(), 0)
        row.refresh_from_db()
        self.assertEqual(row.last_activity_at, row.issued_at)

    def test_generic_rejections(self):
        failures = []
        for state in ("wrong", "unknown", "pending", "inactive", "unusable"):
            self.user.is_active = state != "inactive"
            if state == "unusable":
                self.user.set_unusable_password()
            else:
                self.user.set_password(PASSWORD)
            self.user.save()
            response = self.login(
                "missing@example.com" if state in ("unknown", "pending") else self.account.email,
                "wrong" if state == "wrong" else PASSWORD,
            )
            self.assertEqual(response.status_code, 401)
            body = response.json()
            body.pop("request_id")
            failures.append(body)
        self.assertTrue(all(body == failures[0] for body in failures))
        self.assertFalse(PlatformSession.objects.exists())

    def test_guards_and_framework_auth_do_not_grant_access(self):
        self.client.force_login(self.user)
        self.assertEqual(self.get("/current").status_code, 401)
        data = {"email": self.account.email, "password": PASSWORD}
        token = self.token()
        self.assertEqual(self.post("", data).status_code, 403)
        self.assertEqual(
            self.post("", data, token, HTTP_ORIGIN="https://other.example").status_code, 403
        )
        self.assertEqual(
            self.post("", data, token, HTTP_AUTHORIZATION="Bearer synthetic").status_code, 403
        )
        self.assertEqual(self.get("/current?x=1").status_code, 400)
        self.assertEqual(self.post("", {**data, "extra": "x"}, token).status_code, 400)
        self.assertEqual(
            self.post("", '{"email":"a","email":"b","password":"x"}', token).status_code, 400
        )
        self.assertEqual(self.post("", b"x" * 8193, token).status_code, 413)
        self.assertEqual(self.get("").status_code, 405)
        response = self.client.post(
            BASE,
            "x",
            content_type="text/plain",
            secure=True,
            HTTP_HOST="example.com",
            HTTP_ORIGIN="https://example.com",
            HTTP_X_CSRFTOKEN=token,
        )
        self.assertEqual(response.status_code, 415)
        self.assertFalse(PlatformSession.objects.exists())

    def test_dependency_failure_and_throttling(self):
        with patch("apps.identity.bootstrap.configured_session_admission") as factory:
            factory.return_value.admit.side_effect = DependencyUnavailable
            self.assertEqual(self.login().status_code, 503)
            factory.return_value.admit.side_effect = None
            factory.return_value.admit.return_value = Admission(False, 42)
            response = self.login()
            self.assertEqual(response.status_code, 429)
            self.assertEqual(response["Retry-After"], "42")
        self.assertFalse(PlatformSession.objects.exists())

    @override_settings(
        REGISTRATION_ORIGIN="http://localhost", PLATFORM_SESSION_ALLOW_LOOPBACK_HTTP=False
    )
    def test_http_requires_explicit_loopback_opt_in(self):
        response = self.client.get(BASE + "/csrf", HTTP_HOST="localhost")
        self.assertEqual(response.status_code, 403)

    def test_activity_requires_live_session_and_exact_body(self):
        self.assertEqual(self.login().status_code, 201)
        token = self.token()
        self.assertEqual(
            self.post(
                "/current/activity", {}, token, HTTP_ORIGIN="https://other.example"
            ).status_code,
            403,
        )
        self.assertEqual(
            self.post("/current/activity", {"account": "other"}, token).status_code, 400
        )
        response = self.post("/current/activity", {}, token)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            set(response.json()),
            {"account", "idle_expires_at", "absolute_expires_at", "server_time"},
        )
        self.assertNotIn("modora_session", response.cookies)
        PlatformSession.objects.update(idle_expires_at=timezone.now())
        self.assertEqual(self.post("/current/activity", {}, token).status_code, 401)

    def test_current_and_all_revocation(self):
        from apps.identity.bootstrap import session_service

        self.assertEqual(self.login().status_code, 201)
        first = self.client.cookies["modora_session"].value
        service = session_service()
        second = service.sign_in(self.account.email, PASSWORD, "source", None)
        other_user = get_user_model().objects.create_user(username="other", password=PASSWORD)
        now = timezone.now()
        other = PlatformAccount.objects.create(
            credential=other_user,
            email="other@example.com",
            canonical_email="other@example.com",
            verified_at=now,
            created_at=now,
            updated_at=now,
        )
        other_token = service.sign_in(other.email, PASSWORD, "source", None)
        proof = self.token()
        self.assertEqual(self.post("/current/revoke", {}, None).status_code, 403)
        self.assertEqual(
            self.post("/revoke-all", {"account_id": str(other.pk)}, proof).status_code, 400
        )
        response = self.post("/current/revoke", {}, proof)
        self.assertEqual(response.status_code, 204)
        self.assertEqual(response.cookies["modora_session"]["max-age"], 0)
        self.client.cookies["modora_session"] = first
        self.assertEqual(self.get("/current").status_code, 401)
        self.assertEqual(self.post("/current/revoke", {}, proof).status_code, 204)
        self.client.cookies["modora_session"] = first
        self.assertEqual(self.post("/revoke-all", {}, proof).status_code, 401)
        self.client.cookies["modora_session"] = second
        self.assertEqual(self.post("/revoke-all", {}, proof).status_code, 204)
        self.assertIsNone(service.current(first))
        self.assertIsNone(service.current(second))
        self.assertIsNotNone(service.current(other_token))
