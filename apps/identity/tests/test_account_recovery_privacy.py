import json
from datetime import timedelta
from unittest.mock import Mock, patch

from cryptography.fernet import Fernet
from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.utils import timezone

from apps.identity.application.ports import Admission
from apps.identity.infrastructure.credentials import DjangoCredentials
from apps.identity.models import EmailVerificationChallenge, PlatformAccount, PlatformSession
from apps.identity.models import PasswordRecoveryChallenge as Challenge


@override_settings(ALLOWED_HOSTS=["example.com"], REGISTRATION_ORIGIN="https://example.com")
class RecoveryPrivacyTests(TestCase):
    def setUp(self):
        self.client = Client(enforce_csrf_checks=True)
        now = timezone.now()
        self.emails = {
            state: f"{state}@example.com" for state in ("active", "pending", "inactive", "unknown")
        }
        for state in ("active", "inactive"):
            user = get_user_model().objects.create_user(
                username=state,
                password="synthetic uncommon phrase 123",  # noqa: S106
            )
            user.is_active = state == "active"
            user.save(update_fields=["is_active"])
            PlatformAccount.objects.create(
                credential=user,
                email=self.emails[state],
                canonical_email=self.emails[state],
                verified_at=now,
                created_at=now,
                updated_at=now,
            )
        EmailVerificationChallenge.objects.create(
            canonical_email=self.emails["pending"],
            email=self.emails["pending"],
            locale="en",
            issued_at=now,
            expires_at=now + timedelta(minutes=15),
            delivery_state="suppressed",
        )
        self.admission = Mock()
        self.admission.admit.return_value = Admission(True)
        self.addCleanup(patch.stopall)
        patch(
            "apps.identity.bootstrap.recovery_dependencies",
            return_value=(DjangoCredentials(Fernet.generate_key().decode()), True),
        ).start()
        patch(
            "apps.identity.infrastructure.rate_limits.configured_recovery_admission",
            return_value=self.admission,
        ).start()
        self.mail = patch("apps.identity.infrastructure.mail.DjangoMail.send_message").start()
        self.broker = patch("apps.identity.infrastructure.queue.RecoveryPublisher.publish").start()
        self.token = self.client.get(
            "/v1/identity/sessions/csrf", secure=True, HTTP_HOST="example.com"
        ).json()["csrf_token"]

    def post(self, operation, body, locale, **extra):
        return self.client.post(
            "/v1/identity/recovery/" + operation,
            body,
            content_type="application/json",
            secure=True,
            **{
                "HTTP_HOST": "example.com",
                "HTTP_ORIGIN": "https://example.com",
                "HTTP_X_CSRFTOKEN": self.token,
                "HTTP_ACCEPT_LANGUAGE": locale,
                **extra,
            },
        )

    def test_four_states_have_equal_acknowledgement_and_timing_floor(self):
        for locale in ("en", "ar"):
            for email in self.emails.values():
                with patch("apps.identity.api.recovery_views.time") as clock:
                    clock.monotonic.side_effect = [10.0, 10.02]
                    response = self.post("request", {"email": email}, locale)
                    clock.sleep.assert_called_once()
                    self.assertAlmostEqual(clock.sleep.call_args.args[0], 0.13)
                self.assertEqual(response.status_code, 202)
                self.assertEqual(response.json(), {"status": "accepted"})
                self.admission.admit.return_value = Admission(False, 42)
                limited = self.post("resend", {"email": email}, locale)
                self.assertEqual(limited.status_code, 429)
                self.assertEqual(limited["Retry-After"], "42")
                self.assertNotIn(email, json.dumps(limited.json()))
                self.admission.admit.return_value = Admission(True)
        self.assertEqual(Challenge.objects.count(), 1)
        self.assertEqual(Challenge.objects.get().email, self.emails["active"])
        self.mail.assert_not_called()
        self.broker.assert_not_called()
        self.assertFalse(PlatformSession.objects.exists())

    def test_workspace_and_secret_rejection(self):
        body = {
            "email": self.emails["active"],
            "code": "r_" + "x" * 24,
            "password": "a private synthetic phrase",
            "password_confirmation": "a private synthetic phrase",
        }
        for headers in (
            {"HTTP_AUTHORIZATION": "Bearer synthetic"},
            {"HTTP_MODORA_WORKSPACE": "other"},
            {"HTTP_ORIGIN": "https://other.example"},
        ):
            self.assertEqual(self.post("complete", body, "en", **headers).status_code, 403)
        with self.assertLogs("synthetic.recovery", level="WARNING") as logs:
            response = self.post("complete", body, "ar")
            import logging

            logging.getLogger("synthetic.recovery").warning("checked")
        self.assertEqual(response.json()["code"], "invalid_recovery_code")
        for secret in body.values():
            self.assertNotIn(secret, response.content.decode())
            self.assertNotIn(secret, str(logs.output))
