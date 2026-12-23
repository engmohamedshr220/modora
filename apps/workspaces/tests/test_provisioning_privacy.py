from datetime import timedelta
from unittest.mock import patch

from django.test import Client, TestCase, override_settings
from django.utils import timezone

from apps.workspaces.application.ports import Admission
from apps.workspaces.models import Workspace
from apps.workspaces.tests.helpers import make_account, service
from apps.workspaces.tests.test_provisioning_contract import CREATE, ORIGIN, OWNED


@override_settings(
    ALLOWED_HOSTS=["testserver"],
    REGISTRATION_ORIGIN=ORIGIN,
    PLATFORM_SESSION_LOOPBACK_HTTP=True,
    CSRF_COOKIE_SECURE=False,
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)
class PrivacyTests(TestCase):
    def setUp(self):
        self.account, self.token, self.session = make_account()
        self.client = Client(enforce_csrf_checks=True)
        self.client.cookies["modora_session"] = self.token
        self.csrf = self.client.get("/v1/identity/sessions/csrf").json()["csrf_token"]
        self.headers = {
            "HTTP_ORIGIN": ORIGIN,
            "HTTP_X_CSRFTOKEN": self.csrf,
            "HTTP_IDEMPOTENCY_KEY": "shared",
        }
        self.admission = patch(
            "apps.workspaces.infrastructure.rate_limits.WorkspaceAdmission.admit",
            return_value=Admission(True),
        )
        self.admission.start()
        self.addCleanup(self.admission.stop)

    def create(self, **headers):
        return self.client.post(
            CREATE,
            data='{"name":"Private","default_locale":"en"}',
            content_type="application/json",
            **(self.headers | headers),
        )

    def test_csrf_origin_headers_and_metadata(self):
        for response, status in (
            (
                self.client.post(
                    CREATE, data="{}", content_type="application/json", HTTP_ORIGIN=ORIGIN
                ),
                403,
            ),
            (self.create(HTTP_ORIGIN="https://evil.example"), 403),
            (self.create(HTTP_AUTHORIZATION="Bearer synthetic"), 403),
            (self.client.get(OWNED, HTTP_MODORA_WORKSPACE="synthetic"), 403),
            (self.client.get(OWNED, HTTP_HOST="evil.example"), 403),
            (self.client.get(OWNED + "?x=1"), 400),
        ):
            self.assertEqual(response.status_code, status)
            self.assertEqual(response["Cache-Control"], "no-store")
            self.assertIn("Cookie", response["Vary"])
            self.assertIn("Accept-Language", response["Vary"])
            self.assertEqual(response["Modora-Request-Id"], response.json()["request_id"])
        self.assertFalse(Workspace.objects.exists())

    def test_expired_revoked_and_ineligible(self):
        now = timezone.now()
        self.session.issued_at = now - timedelta(minutes=20)
        self.session.last_activity_at = self.session.issued_at
        self.session.idle_expires_at = now - timedelta(seconds=1)
        self.session.save()
        self.assertEqual(self.client.get(OWNED).status_code, 401)
        self.assertEqual(self.create().status_code, 401)
        self.session.delete()
        self.assertEqual(self.client.get(OWNED).status_code, 401)
        self.client.cookies.pop("modora_session")
        self.assertEqual(self.create().status_code, 401)
        self.assertFalse(Workspace.objects.exists())
        account, token, _ = make_account()
        account.credential.is_active = False
        account.credential.save(update_fields=["is_active"])
        self.client.cookies["modora_session"] = token
        self.assertEqual(self.client.get(OWNED).status_code, 401)

    def test_same_key_is_account_scoped_and_reads_are_passive(self):
        first = self.create()
        self.assertEqual(first.status_code, 201)
        other, token, session = make_account()
        self.client.cookies["modora_session"] = token
        self.assertEqual(self.client.get(OWNED).json(), {"workspace": None})
        second = self.create()
        self.assertEqual(second.status_code, 201)
        self.assertNotEqual(first.json()["id"], second.json()["id"])
        self.assertEqual(self.client.get(OWNED).json()["workspace"], second.json())
        session.refresh_from_db()
        self.assertEqual(session.last_activity_at, session.issued_at)
        self.assertNotEqual(other.pk, self.account.pk)
        self.assertEqual(Workspace.objects.count(), 2)
        self.assertIsNotNone(service().current_account_id(token))
