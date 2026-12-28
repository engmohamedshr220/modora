from uuid import UUID

from apps.crm.application.ports import (
    LeadActorContext,
    LeadCredentialActor,
    LeadEntitlementRequired,
    LeadNotFound,
    LeadPermissionDenied,
    LeadSessionActor,
)
from apps.identity.application.ports import AuthenticationRequired, DependencyUnavailable
from apps.identity.application.sessions import current_account_id, locked_account_id
from apps.integrations.application.credential_auth import require_active_credential
from apps.integrations.application.credential_types import (
    CredentialAuthenticationRequired,
    CredentialPermissionDenied,
)
from apps.workspaces.application.entitlements import require_crm_access
from apps.workspaces.application.permissions import (
    WORKSPACE_WIDE_SCOPE,
    lock_workspace,
    resolve_crm_lead_scope,
)
from apps.workspaces.application.ports import EntitlementRequired


class LeadAuthority:
    def authorize(self, actor, workspace_id: UUID, *, write: bool, lock: bool) -> LeadActorContext:
        if isinstance(actor, LeadCredentialActor):
            if actor.workspace_id != workspace_id:
                raise LeadNotFound
            if lock and not lock_workspace(workspace_id):
                raise LeadNotFound
            scope_key = "crm:write" if write else "crm:read"
            try:
                require_active_credential(actor.credential_id, workspace_id, scope_key, lock=lock)
            except CredentialAuthenticationRequired as error:
                raise AuthenticationRequired from error
            except CredentialPermissionDenied as error:
                raise LeadPermissionDenied from error
            scope = WORKSPACE_WIDE_SCOPE
            actor_type = "api_credential"
            actor_id = actor.credential_id
        elif isinstance(actor, LeadSessionActor):
            account_id = locked_account_id(actor.token) if lock else current_account_id(actor.token)
            try:
                scope = resolve_crm_lead_scope(account_id, workspace_id, lock=lock)
            except DependencyUnavailable:
                raise
            if scope is None:
                raise LeadNotFound
            if write:
                write_scope = resolve_crm_lead_scope(
                    account_id, workspace_id, write=True, lock=lock
                )
                if write_scope is None:
                    raise LeadPermissionDenied
                scope = write_scope
            actor_type = "member"
            actor_id = scope.membership_id
        else:
            raise LeadNotFound

        try:
            require_crm_access(workspace_id)
        except EntitlementRequired as error:
            raise LeadEntitlementRequired from error
        return LeadActorContext(actor_type=actor_type, actor_id=actor_id, scope=scope)


__all__ = ["LeadAuthority"]


class DealAuthority:
    """Resolve current deal permissions at each admission and under workspace lock."""

    def authorize(
        self, actor, workspace_id: UUID, *, write=False, pipeline_write=False, lock=False
    ):
        from apps.workspaces.application.permissions import resolve_crm_deal_scope

        if isinstance(actor, LeadCredentialActor):
            if actor.workspace_id != workspace_id:
                raise LeadNotFound
            if lock and not lock_workspace(workspace_id):
                raise LeadNotFound
            required = (
                "pipeline:write" if pipeline_write else "deals:write" if write else "deals:read"
            )
            try:
                require_active_credential(actor.credential_id, workspace_id, required, lock=lock)
            except CredentialAuthenticationRequired as error:
                raise AuthenticationRequired from error
            except CredentialPermissionDenied as error:
                raise LeadPermissionDenied from error
            context = LeadActorContext("api_credential", actor.credential_id, WORKSPACE_WIDE_SCOPE)
        elif isinstance(actor, LeadSessionActor):
            account_id = locked_account_id(actor.token) if lock else current_account_id(actor.token)
            scope = resolve_crm_deal_scope(account_id, workspace_id, lock=lock)
            if scope is None:
                raise LeadNotFound
            if write or pipeline_write:
                scope = resolve_crm_deal_scope(
                    account_id, workspace_id, write=write, pipeline_write=pipeline_write, lock=lock
                )
                if scope is None:
                    raise LeadPermissionDenied
            context = LeadActorContext("member", scope.membership_id, scope)
        else:
            raise LeadNotFound
        try:
            require_crm_access(workspace_id)
        except EntitlementRequired as error:
            raise LeadEntitlementRequired from error
        return context


class FollowUpAuthority:
    """Resolve follow-up privileges against current membership or credential."""

    def authorize(self, actor, workspace_id: UUID, *, action="read", lock=False):
        from apps.workspaces.application.permissions import resolve_crm_follow_up_scope

        if action not in {"read", "write", "complete"}:
            raise ValueError("action")
        if isinstance(actor, LeadCredentialActor):
            if actor.workspace_id != workspace_id:
                raise LeadNotFound
            if lock and not lock_workspace(workspace_id):
                raise LeadNotFound
            try:
                require_active_credential(
                    actor.credential_id, workspace_id, f"follow_ups:{action}", lock=lock
                )
            except CredentialAuthenticationRequired as error:
                raise AuthenticationRequired from error
            except CredentialPermissionDenied as error:
                raise LeadPermissionDenied from error
            context = LeadActorContext("api_credential", actor.credential_id, WORKSPACE_WIDE_SCOPE)
        elif isinstance(actor, LeadSessionActor):
            account_id = locked_account_id(actor.token) if lock else current_account_id(actor.token)
            scope = resolve_crm_follow_up_scope(account_id, workspace_id, lock=lock)
            if scope is None:
                raise LeadNotFound
            if action != "read":
                scope = resolve_crm_follow_up_scope(
                    account_id, workspace_id, action=action, lock=lock
                )
                if scope is None:
                    raise LeadPermissionDenied
            context = LeadActorContext("member", scope.membership_id, scope)
        else:
            raise LeadNotFound
        try:
            require_crm_access(workspace_id)
        except EntitlementRequired as error:
            raise LeadEntitlementRequired from error
        return context
