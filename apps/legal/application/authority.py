from uuid import UUID

from apps.identity.application.ports import AuthenticationRequired, DependencyUnavailable
from apps.identity.application.sessions import current_account_id, locked_account_id
from apps.integrations.application.credential_auth import require_active_credential
from apps.integrations.application.credential_types import (
    CredentialAuthenticationRequired,
    CredentialPermissionDenied,
)
from apps.legal.application.ports import (
    LegalActorContext,
    LegalCredentialActor,
    LegalSessionActor,
)
from apps.legal.domain.errors import (
    LegalEntitlementRequired,
    LegalNotFound,
    LegalPermissionDenied,
)
from apps.workspaces.application.entitlements import require_legal_access
from apps.workspaces.application.permissions import (
    WORKSPACE_WIDE_SCOPE,
    lock_workspace,
    resolve_membership_scope,
)
from apps.workspaces.application.ports import EntitlementRequired
from apps.workspaces.domain.permissions import (
    READ_LEGAL_CASES,
    READ_LEGAL_DOCUMENTS,
    READ_LEGAL_TASKS,
    WRITE_LEGAL_CASES,
    WRITE_LEGAL_DOCUMENTS,
    WRITE_LEGAL_TASKS,
)


class LegalAuthority:
    def _authorize(
        self,
        actor,
        workspace_id: UUID,
        *,
        read_permission: str,
        write_permission: str,
        write: bool = False,
        lock: bool = False,
    ) -> LegalActorContext:
        if isinstance(actor, LegalCredentialActor):
            if actor.workspace_id != workspace_id:
                raise LegalNotFound
            if lock and not lock_workspace(workspace_id):
                raise LegalNotFound
            scope_key = write_permission if write else read_permission
            try:
                require_active_credential(actor.credential_id, workspace_id, scope_key, lock=lock)
            except CredentialAuthenticationRequired as error:
                raise AuthenticationRequired from error
            except CredentialPermissionDenied as error:
                raise LegalPermissionDenied from error
            scope = WORKSPACE_WIDE_SCOPE
            actor_type = "api_credential"
            actor_id = actor.credential_id
            account_id = None
        elif isinstance(actor, LegalSessionActor):
            account_id = locked_account_id(actor.token) if lock else current_account_id(actor.token)
            try:
                read_scope = resolve_membership_scope(
                    account_id, workspace_id, read_permission, lock=lock
                )
            except DependencyUnavailable:
                raise
            if read_scope is None:
                raise LegalNotFound
            if write:
                write_scope = resolve_membership_scope(
                    account_id, workspace_id, write_permission, lock=lock
                )
                if write_scope is None:
                    raise LegalPermissionDenied
                scope = write_scope
            else:
                scope = read_scope
            actor_type = "member"
            actor_id = scope.membership_id
        else:
            raise LegalNotFound

        try:
            require_legal_access(workspace_id)
        except EntitlementRequired as error:
            raise LegalEntitlementRequired from error
        return LegalActorContext(
            actor_type=actor_type,
            actor_id=actor_id,
            account_id=account_id,
            scope=scope,
        )

    def authorize_cases(
        self, actor, workspace_id: UUID, *, write: bool = False, lock: bool = False
    ) -> LegalActorContext:
        return self._authorize(
            actor,
            workspace_id,
            read_permission=READ_LEGAL_CASES,
            write_permission=WRITE_LEGAL_CASES,
            write=write,
            lock=lock,
        )

    def authorize_documents(
        self, actor, workspace_id: UUID, *, write: bool = False, lock: bool = False
    ) -> LegalActorContext:
        return self._authorize(
            actor,
            workspace_id,
            read_permission=READ_LEGAL_DOCUMENTS,
            write_permission=WRITE_LEGAL_DOCUMENTS,
            write=write,
            lock=lock,
        )

    def authorize_tasks(
        self, actor, workspace_id: UUID, *, write: bool = False, lock: bool = False
    ) -> LegalActorContext:
        return self._authorize(
            actor,
            workspace_id,
            read_permission=READ_LEGAL_TASKS,
            write_permission=WRITE_LEGAL_TASKS,
            write=write,
            lock=lock,
        )
