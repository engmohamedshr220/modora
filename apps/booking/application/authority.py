from contextlib import contextmanager
from dataclasses import dataclass, field
from uuid import UUID

from django.db import InterfaceError, OperationalError

from apps.catalog.application.ports import RateLimited, Unavailable
from apps.identity.application.ports import DependencyUnavailable
from apps.integrations.application.credential_auth import require_active_credential
from apps.workspaces.application.permissions import (
    WORKSPACE_WIDE_SCOPE,
    lock_workspace,
    resolve_membership_scope,
)
from apps.workspaces.application.ports import Unavailable as WorkspaceUnavailable


@dataclass(frozen=True)
class BookingSession:
    token: str | None = field(repr=False)
    source: str


@dataclass(frozen=True)
class BookingCredential:
    credential_id: UUID


class BookingNotFound(Exception):
    pass


@contextmanager
def map_booking_dependencies():
    try:
        yield
    except WorkspaceUnavailable as error:
        raise Unavailable(error.retry_after) from error
    except (InterfaceError, OperationalError, DependencyUnavailable) as error:
        raise Unavailable from error


class BookingAuthority:
    def __init__(self, current_account, locked_account, admission):
        self.current_account = current_account
        self.locked_account = locked_account
        self.admission = admission

    def authorize_scoped(
        self,
        actor,
        workspace_id,
        permission,
        *,
        write=False,
        lock=False,
        credential_scope=None,
        _skip_admission=False,
    ):
        if isinstance(actor, BookingCredential):
            if lock and not lock_workspace(workspace_id):
                raise BookingNotFound
            required_scope = credential_scope if credential_scope is not None else permission
            require_active_credential(actor.credential_id, workspace_id, required_scope, lock=lock)
            return "api_credential", actor.credential_id, WORKSPACE_WIDE_SCOPE
        account = self.locked_account(actor.token) if lock else self.current_account(actor.token)
        scope = resolve_membership_scope(account, workspace_id, permission, lock=lock)
        if scope is None:
            raise BookingNotFound
        if not lock and not _skip_admission:
            decision = self.admission.admit(
                "write" if write else "read", account, workspace_id, actor.source
            )
            if not decision.allowed:
                raise RateLimited(decision.retry_after)
        return "member", scope.membership_id, scope

    def reauthorize_scoped(self, actor, workspace_id, permission):
        """Recheck current authority within a request already charged for admission."""
        return self.authorize_scoped(actor, workspace_id, permission, _skip_admission=True)

    def authorize(
        self, actor, workspace_id, permission, *, write=False, lock=False, credential_scope=None
    ):
        actor_type, actor_id, _ = self.authorize_scoped(
            actor,
            workspace_id,
            permission,
            write=write,
            lock=lock,
            credential_scope=credential_scope,
        )
        return actor_type, actor_id
