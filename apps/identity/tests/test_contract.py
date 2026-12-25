from unittest.mock import patch

from cryptography.fernet import Fernet
from django.contrib.auth import get_user_model
from django.contrib.sessions.models import Session
from django.test import TestCase, override_settings

from apps.identity.application.ports import Admission
from apps.identity.application.services import RegistrationService
from apps.identity.infrastructure.credentials import DjangoCredentials
from apps.identity.models import EmailVerificationChallenge, PlatformAccount, PlatformSession


class AllowAdmission:
    def admit(self, operation, source, address):
        return Admission(True)


class NoPublisher:
    def publish(self, generation):
        pass


@override_settings(
    ALLOWED_HOSTS=["testserver"],
    REGISTRATION_ORIGIN="http://testserver",
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)
class RegistrationContractTests(TestCase):
    def setUp(self):
        self.credentials = DjangoCredentials(Fernet.generate_key().decode())
        self.service = RegistrationService(self.credentials, AllowAdmission(), NoPublisher(), True)
        self.patch = patch(
            "apps.identity.api.views.registration_service", return_value=self.service
        )
        self.patch.start()
        self.addCleanup(self.patch.stop)

    def post(self, operation, data, **headers):
        return self.client.post(
            f"/v1/identity/registrations/{operation}",
            data,
            content_type="application/json",
            **{"HTTP_ORIGIN": "http://testserver", **headers},
        )

    def issue(self, email="person@example.com"):
        response = self.post("request", {"email": email})
        self.assertEqual(response.status_code, 202)
        row = EmailVerificationChallenge.objects.get(canonical_email=email.lower())
        return self.credentials.reveal(row.encrypted_code, str(row.generation), row.canonical_email)

    def test_verified_receipt_has_no_session_or_tenant_effects(self):
        code = self.issue()
        response = self.post(
            "complete",
            {"email": "PERSON@example.com", "code": code, "password": "a long uncommon phrase 123"},
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json(), {"status": "verified"})
        self.assertEqual(PlatformAccount.objects.count(), 1)
        self.assertEqual(get_user_model().objects.count(), 1)
        self.assertEqual(Session.objects.count(), 0)
        self.assertEqual(PlatformSession.objects.count(), 0)
        self.assertNotIn("modora_session", response.cookies)
        self.assertNotIn("sessionid", response.cookies)
        self.assertEqual(response["Cache-Control"], "no-store")
        self.assertNotIn(code, response.content.decode())
        self.assertEqual(
            self.post(
                "complete",
                {
                    "email": "person@example.com",
                    "code": code,
                    "password": "a long uncommon phrase 123",
                },
            ).json()["code"],
            "invalid_verification",
        )

    def test_password_correction_keeps_proof(self):
        code = self.issue()
        response = self.post(
            "complete", {"email": "person@example.com", "code": code, "password": "short"}
        )
        self.assertEqual(
            response.json()["errors"],
            [{"field": "password", "code": "invalid", "message": "Check the submitted fields."}],
        )
        self.assertNotIn("short", response.content.decode())
        self.assertEqual(
            self.post(
                "complete",
                {
                    "email": "person@example.com",
                    "code": code,
                    "password": "a long uncommon phrase 123",
                },
            ).status_code,
            201,
        )

    def test_resend_and_cooldown_response(self):
        code = self.issue()
        from apps.identity.application.ports import Admission

        with patch.object(self.service.admission, "admit", return_value=Admission(False, 42)):
            response = self.post("resend", {"email": "person@example.com"})
        self.assertEqual(response.status_code, 429)
        self.assertEqual(response["Retry-After"], "42")
        self.assertEqual(
            self.post(
                "complete",
                {
                    "email": "person@example.com",
                    "code": code,
                    "password": "a long uncommon phrase 123",
                },
            ).status_code,
            201,
        )

    def test_account_states_are_indistinguishable_and_existing_is_untouched(self):
        from apps.identity.application.delivery import DeliveryService
        from apps.identity.tests.helpers import NoPublisher
        from apps.identity.tests.test_delivery import RecordingMail

        code = self.issue()
        self.service.complete("person@example.com", code, "a long uncommon phrase 123", "source")
        account = PlatformAccount.objects.get()
        credential = account.credential
        original_hash, verified = credential.password, account.verified_at
        responses = [
            self.post("request", {"email": address})
            for address in ("new@example.com", "new@example.com", "PERSON@example.com")
        ]
        for response in responses:
            self.assertEqual(response.status_code, 202)
            self.assertEqual(response.json(), {"status": "accepted"})
        row = EmailVerificationChallenge.objects.get(canonical_email="person@example.com")
        mail = RecordingMail()
        DeliveryService(self.credentials, mail, NoPublisher()).deliver(row.generation)
        self.assertEqual(mail.sent, [])
        account.refresh_from_db()
        credential.refresh_from_db()
        self.assertEqual(credential.password, original_hash)
        self.assertEqual(account.verified_at, verified)

    def test_transport_guards_and_redaction(self):
        for headers in (
            {"HTTP_ORIGIN": "https://other.example"},
            {"HTTP_AUTHORIZATION": "Bearer synthetic"},
            {"HTTP_MODORA_WORKSPACE": "synthetic"},
        ):
            self.assertEqual(
                self.post("request", {"email": "person@example.com"}, **headers).status_code, 403
            )
        self.assertEqual(
            self.post("request", {"email": "person@example.com", "extra": "secret"}).status_code,
            400,
        )
        response = self.client.post(
            "/v1/identity/registrations/request",
            b"x" * 8193,
            content_type="application/json",
            HTTP_ORIGIN="http://testserver",
        )
        self.assertEqual(response.status_code, 413)
        self.service.enabled = False
        self.assertEqual(self.post("request", {"email": "person@example.com"}).status_code, 503)
        self.assertFalse(EmailVerificationChallenge.objects.exists())
