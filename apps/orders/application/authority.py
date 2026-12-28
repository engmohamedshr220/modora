from uuid import UUID

from apps.identity.application.ports import AuthenticationRequired, DependencyUnavailable
from apps.identity.application.sessions import current_account_id, locked_account_id
from apps.integrations.application.credential_auth import require_active_credential
from apps.integrations.application.credential_types import (
    CredentialAuthenticationRequired,
    CredentialPermissionDenied,
)
from apps.orders.application.ports import (
    OrdersActorContext,
    OrdersCredentialActor,
    OrdersSessionActor,
)
from apps.orders.domain.errors import (
    OrdersEntitlementRequired,
    OrdersNotFound,
    OrdersPermissionDenied,
)
from apps.workspaces.application.entitlements import require_orders_access
from apps.workspaces.application.permissions import (
    WORKSPACE_WIDE_SCOPE,
    lock_workspace,
    resolve_membership_scope,
)
from apps.workspaces.application.ports import EntitlementRequired
from apps.workspaces.domain.permissions import READ_MENU, READ_ORDERS, WRITE_MENU, WRITE_ORDERS


class OrdersAuthority:
    def _authorize(
        self,
        actor,
        workspace_id: UUID,
        *,
        read_permission: str,
        write_permission: str,
        write: bool = False,
        lock: bool = False,
    ) -> OrdersActorContext:
        if isinstance(actor, OrdersCredentialActor):
            if actor.workspace_id != workspace_id:
                raise OrdersNotFound
            if lock and not lock_workspace(workspace_id):
                raise OrdersNotFound
            scope_key = write_permission if write else read_permission
            try:
                require_active_credential(actor.credential_id, workspace_id, scope_key, lock=lock)
            except CredentialAuthenticationRequired as error:
                raise AuthenticationRequired from error
            except CredentialPermissionDenied as error:
                raise OrdersPermissionDenied from error
            scope = WORKSPACE_WIDE_SCOPE
            actor_type = "api_credential"
            actor_id = actor.credential_id
        elif isinstance(actor, OrdersSessionActor):
            account_id = locked_account_id(actor.token) if lock else current_account_id(actor.token)
            try:
                read_scope = resolve_membership_scope(
                    account_id, workspace_id, read_permission, lock=lock
                )
            except DependencyUnavailable:
                raise
            if read_scope is None:
                raise OrdersNotFound
            if write:
                write_scope = resolve_membership_scope(
                    account_id, workspace_id, write_permission, lock=lock
                )
                if write_scope is None:
                    raise OrdersPermissionDenied
                scope = write_scope
            else:
                scope = read_scope
            actor_type = "member"
            actor_id = scope.membership_id
        else:
            raise OrdersNotFound

        try:
            require_orders_access(workspace_id)
        except EntitlementRequired as error:
            raise OrdersEntitlementRequired from error
        return OrdersActorContext(actor_type=actor_type, actor_id=actor_id, scope=scope)

    def authorize_menu(
        self,
        actor,
        workspace_id: UUID,
        *,
        write: bool = False,
        lock: bool = False,
    ) -> OrdersActorContext:
        return self._authorize(
            actor,
            workspace_id,
            read_permission=READ_MENU,
            write_permission=WRITE_MENU,
            write=write,
            lock=lock,
        )

    def authorize_orders(
        self,
        actor,
        workspace_id: UUID,
        *,
        write: bool = False,
        lock: bool = False,
    ) -> OrdersActorContext:
        return self._authorize(
            actor,
            workspace_id,
            read_permission=READ_ORDERS,
            write_permission=WRITE_ORDERS,
            write=write,
            lock=lock,
        )
