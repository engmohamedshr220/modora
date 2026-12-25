from contextlib import contextmanager
from dataclasses import dataclass, field
from uuid import UUID

from django.db import InterfaceError, OperationalError

from apps.catalog.application.ports import RateLimited, Unavailable
from apps.identity.application.ports import DependencyUnavailable
from apps.integrations.application.credential_auth import require_active_credential
from apps.workspaces.application.permissions import lock_workspace, owner_membership_for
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

    def authorize(self, actor, workspace_id, permission, *, write=False, lock=False):
        if isinstance(actor, BookingCredential):
            if lock and not lock_workspace(workspace_id):
                raise BookingNotFound
            require_active_credential(actor.credential_id, workspace_id, permission, lock=lock)
            return "api_credential", actor.credential_id
        account = self.locked_account(actor.token) if lock else self.current_account(actor.token)
        member = owner_membership_for(account, workspace_id, permission, lock=lock)
        if member is None:
            raise BookingNotFound
        if not lock:
            decision = self.admission.admit(
                "write" if write else "read", account, workspace_id, actor.source
            )
            if not decision.allowed:
                raise RateLimited(decision.retry_after)
        return "member", member
