from unittest.mock import patch
from uuid import UUID

from django.test import Client

from apps.integrations.application.credential_types import CredentialAdmission
from apps.workspaces.tests.helpers import make_account, service

ORIGIN = "http://localhost"
BASE = "/v1/api_credentials"


class CredentialFixture:
    def setUp(self):
        super().setUp()
        self.owner, self.token, self.session = make_account()
        workspace = service().create(self.token, "Clinic", "en", "key", "local", None).body
        self.workspace = UUID(workspace["id"])
        self.client = Client(enforce_csrf_checks=True, HTTP_HOST="localhost")
        self.client.cookies["modora_session"] = self.token
        self.csrf = self.client.get("/v1/identity/sessions/csrf").json()["csrf_token"]
        admission = patch(
            "apps.integrations.infrastructure.credential_admission.CredentialRateLimits.admit",
            return_value=CredentialAdmission(True),
        )
        self.admit = admission.start()
        self.addCleanup(admission.stop)

    def manage(self, method="get", path=BASE, *, data=None, workspace=None, key=None, **extra):
        headers = {
            "HTTP_MODORA_WORKSPACE": str(workspace or self.workspace),
            "HTTP_ORIGIN": ORIGIN,
            "HTTP_X_CSRFTOKEN": self.csrf,
        }
        if key is not None:
            headers["HTTP_IDEMPOTENCY_KEY"] = key
        if data is not None:
            headers["content_type"] = "application/json"
            headers["data"] = data
        return getattr(self.client, method)(path, **(headers | extra))

    def issue(self, label="Integration", scopes=None, key="issue"):
        return self.manage(
            "post", data={"label": label, "scopes": scopes or ["workspace_settings:read"]}, key=key
        )
