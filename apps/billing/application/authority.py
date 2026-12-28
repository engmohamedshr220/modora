from uuid import UUID

from apps.billing.application.ports import (
    BillingActorContext,
    BillingCredentialActor,
    BillingSessionActor,
)
from apps.billing.domain.errors import (
    BillingEntitlementRequired,
    BillingPermissionDenied,
    BillingRecordNotFound,
)
from apps.identity.application.ports import AuthenticationRequired, DependencyUnavailable
from apps.identity.application.sessions import current_account_id, locked_account_id
from apps.integrations.application.credential_auth import require_active_credential
from apps.integrations.application.credential_types import (
    CredentialAuthenticationRequired,
    CredentialPermissionDenied,
)
from apps.workspaces.application.entitlements import require_billing_access
from apps.workspaces.application.permissions import (
    WORKSPACE_WIDE_SCOPE,
    lock_workspace,
    resolve_membership_scope,
)
from apps.workspaces.application.ports import EntitlementRequired
from apps.workspaces.domain.permissions import READ_BILLING, WRITE_BILLING


class BillingAuthority:
    def authorize(
        self,
        actor,
        workspace_id: UUID,
        *,
        write: bool = False,
        lock: bool = False,
    ) -> BillingActorContext:
        if isinstance(actor, BillingCredentialActor):
            if actor.workspace_id != workspace_id:
                raise BillingRecordNotFound
            if lock and not lock_workspace(workspace_id):
                raise BillingRecordNotFound
            scope_key = WRITE_BILLING if write else READ_BILLING
            try:
                require_active_credential(actor.credential_id, workspace_id, scope_key, lock=lock)
            except CredentialAuthenticationRequired as error:
                raise AuthenticationRequired from error
            except CredentialPermissionDenied as error:
                raise BillingPermissionDenied from error
            scope = WORKSPACE_WIDE_SCOPE
            actor_type = "api_credential"
            actor_id = actor.credential_id
        elif isinstance(actor, BillingSessionActor):
            account_id = locked_account_id(actor.token) if lock else current_account_id(actor.token)
            try:
                read_scope = resolve_membership_scope(
                    account_id, workspace_id, READ_BILLING, lock=lock
                )
            except DependencyUnavailable:
                raise
            if read_scope is None:
                raise BillingRecordNotFound
            if write:
                write_scope = resolve_membership_scope(
                    account_id, workspace_id, WRITE_BILLING, lock=lock
                )
                if write_scope is None:
                    raise BillingPermissionDenied
                scope = write_scope
            else:
                scope = read_scope
            actor_type = "member"
            actor_id = scope.membership_id
        else:
            raise BillingRecordNotFound

        try:
            require_billing_access(workspace_id)
        except EntitlementRequired as error:
            raise BillingEntitlementRequired from error
        return BillingActorContext(actor_type=actor_type, actor_id=actor_id, scope=scope)
