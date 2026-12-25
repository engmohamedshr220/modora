from datetime import timedelta
from uuid import uuid4

from django.test import Client, TestCase, override_settings

from apps.integrations.application.credential_auth import require_scope
from apps.integrations.application.credential_types import (
    CredentialAdmission,
    CredentialAuthenticationRequired,
    CredentialPermissionDenied,
    CredentialUnavailable,
)
from apps.integrations.bootstrap import credential_authentication
from apps.integrations.domain.credentials import READ, WRITE
from apps.integrations.models import ApiCredential
from apps.integrations.tests.helpers import BASE, CredentialFixture


@override_settings(
    ALLOWED_HOSTS=["localhost"],
    REGISTRATION_ORIGIN="http://localhost",
    PLATFORM_SESSION_LOOPBACK_HTTP=True,
    CSRF_COOKIE_SECURE=False,
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)
class CredentialAuthTests(CredentialFixture, TestCase):
    def test_self_inspection_and_exact_scopes(self):
        external = Client(HTTP_HOST="localhost")
        for index, scopes in enumerate(([READ], [WRITE], [READ, WRITE])):
            issued = self.issue(scopes=scopes, key=str(index)).json()
            secret = issued.pop("secret")
            response = external.get(BASE + "/self", HTTP_AUTHORIZATION="bEaReR " + secret)
            self.assertEqual(response.status_code, 200, response.content)
            self.assertEqual(response.json(), issued)
            self.assertEqual(response["Cache-Control"], "no-store")
            self.assertIn("Authorization", response["Vary"])
            self.assertNotIn(secret, response.content.decode())
            auth = credential_authentication()
            with self.assertNumQueries(1):
                principal = auth.authenticate_credential(secret, source="local")
            self.assertEqual(principal.workspace_id, self.workspace)
            for scope in (READ, WRITE):
                if scope in scopes:
                    require_scope(principal, scope)
                else:
                    with self.assertRaises(CredentialPermissionDenied):
                        require_scope(principal, scope)
            with self.assertRaises(CredentialPermissionDenied):
                require_scope(principal, "unknown")
            self.assertEqual(
                external.get(
                    "/v1/workspaces/current",
                    HTTP_AUTHORIZATION="Bearer " + secret,
                    HTTP_MODORA_WORKSPACE=str(self.workspace),
                ).status_code,
                403,
            )

    def test_uniform_failure_and_boundaries(self):
        issued = self.issue().json()
        secret = issued["secret"]
        external = Client(HTTP_HOST="localhost")
        for header in (
            "",
            "Basic x",
            "Bearer  " + secret,
            "Bearer " + secret + ",other",
            "Bearer mdc_" + "x" * 43,
        ):
            response = external.get(BASE + "/self", HTTP_AUTHORIZATION=header)
            self.assertEqual(response.status_code, 401)
            self.assertEqual(response["WWW-Authenticate"], "Bearer")
            self.assertEqual(response.json()["code"], "authentication_required")
        self.assertEqual(
            self.client.get(BASE + "/self", HTTP_AUTHORIZATION="Bearer " + secret).status_code, 403
        )
        self.assertEqual(
            external.get(
                BASE + "/self",
                HTTP_AUTHORIZATION="Bearer " + secret,
                HTTP_MODORA_WORKSPACE=str(uuid4()),
            ).status_code,
            400,
        )
        row = ApiCredential.objects.get(pk=issued["id"])
        auth = credential_authentication()
        auth.clock = lambda: row.expires_at - timedelta(microseconds=1)
        auth.authenticate_credential(secret, source="local")
        auth.clock = lambda: row.expires_at
        with self.assertRaises(CredentialAuthenticationRequired):
            auth.authenticate_credential(secret, source="local")
        row.revoked_at = row.created_at + timedelta(seconds=1)
        row.save(update_fields=["revoked_at"])
        self.assertEqual(
            external.get(BASE + "/self", HTTP_AUTHORIZATION="Bearer " + secret).status_code, 401
        )

    def test_admission_before_lookup_and_fail_closed(self):
        auth = credential_authentication()
        self.admit.return_value = CredentialAdmission(False, 12)
        with self.assertNumQueries(0):
            from apps.integrations.application.credential_types import CredentialRateLimited

            with self.assertRaises(CredentialRateLimited):
                auth.authenticate_credential("malformed", source="local")
        self.admit.assert_called_with("bearer_source", source="local")
        self.admit.return_value = CredentialAdmission(True)
        with self.assertNumQueries(0), self.assertRaises(CredentialAuthenticationRequired):
            auth.authenticate_credential(None, source="local")
        secret = self.issue().json()["secret"]
        self.admit.side_effect = [CredentialAdmission(True), CredentialUnavailable()]
        with self.assertRaises(CredentialUnavailable):
            auth.authenticate_credential(secret, source="local")
        self.admit.side_effect = CredentialUnavailable()
        response = Client(HTTP_HOST="localhost").get(
            BASE + "/self", HTTP_AUTHORIZATION="Bearer " + secret
        )
        self.assertEqual(response.status_code, 503)
        self.assertNotIn(secret, response.content.decode())
