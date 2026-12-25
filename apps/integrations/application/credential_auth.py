from django.utils import timezone

from apps.integrations.application.credential_types import (
    CredentialAuthenticationRequired,
    CredentialPermissionDenied,
    CredentialPrincipal,
    CredentialRateLimited,
)
from apps.integrations.application.credentials import map_dependencies, metadata
from apps.integrations.domain.credentials import SCOPE_BITS, credential_status
from apps.integrations.models import ApiCredential


class CredentialAuthentication:
    def __init__(self, tokens, admission, clock):
        self.tokens = tokens
        self.admission = admission
        self.clock = clock

    def _admit(self, group, **identifiers):
        result = self.admission.admit(group, **identifiers)
        if not result.allowed:
            raise CredentialRateLimited(result.retry_after)

    @map_dependencies
    def authenticate_credential(self, token, *, source):
        self._admit("bearer_source", source=source)
        digest = self.tokens.digest(token)
        if digest is None:
            raise CredentialAuthenticationRequired
        row = ApiCredential.objects.filter(secret_digest=digest).first()
        now = self.clock()
        if row is None or credential_status(row.revoked_at, row.expires_at, now) != "active":
            raise CredentialAuthenticationRequired
        self._admit("bearer_verified", credential=row.pk, workspace=row.workspace_id)
        return CredentialPrincipal(metadata(row, now))

    def inspect(self, token, *, source):
        return self.authenticate_credential(token, source=source).metadata


def require_scope(principal, scope):
    if scope not in SCOPE_BITS or scope not in principal.scopes:
        raise CredentialPermissionDenied


def require_active_credential(credential_id, workspace_id, scope, *, lock=False):
    """Recheck credential authority inside the transaction performing a guarded mutation."""
    query = ApiCredential.objects
    if lock:
        query = query.select_for_update()
    credential = query.filter(id=credential_id, workspace_id=workspace_id).first()
    if (
        credential is None
        or credential_status(credential.revoked_at, credential.expires_at, timezone.now())
        != "active"
    ):
        raise CredentialAuthenticationRequired
    if scope not in SCOPE_BITS or not credential.scope_mask & SCOPE_BITS[scope]:
        raise CredentialPermissionDenied
