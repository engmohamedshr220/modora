from contextlib import contextmanager
from dataclasses import dataclass, field
from uuid import UUID

from django.db import InterfaceError, OperationalError, transaction
from django.utils import timezone

from apps.catalog.application.ports import RateLimited, Unavailable
from apps.catalog.domain.profile import parse_etag
from apps.catalog.domain.schedules import normalize_weekly_hours
from apps.catalog.models import Location, ProviderAssignment, ProviderSchedule
from apps.identity.application.ports import DependencyUnavailable
from apps.integrations.application.credential_auth import require_active_credential
from apps.integrations.application.events import record_event
from apps.workspaces.application.entitlements import require_module_access
from apps.workspaces.application.permissions import (
    WORKSPACE_WIDE_SCOPE,
    lock_workspace,
    owner_membership_for,
    resolve_membership_scope,
    scope_allows_target,
)
from apps.workspaces.application.ports import Unavailable as WorkspaceUnavailable
from apps.workspaces.domain.entitlements import APPOINTMENT_BOOKING
from apps.workspaces.domain.permissions import READ_SCHEDULES, WRITE_SCHEDULES


class ScheduleNotFound(Exception):
    pass


class SchedulePreconditionRequired(Exception):
    pass


class StaleSchedule(Exception):
    pass


class ScheduleValidation(Exception):
    pass


@dataclass(frozen=True)
class SessionActor:
    token: str | None = field(repr=False)
    source: str


@dataclass(frozen=True)
class CredentialActor:
    credential_id: UUID


def weekly_schedule_context(workspace_id, provider_id, location_id):
    pair = {"workspace_id": workspace_id, "provider_id": provider_id, "location_id": location_id}
    zone = (
        ProviderAssignment.objects.filter(
            **pair,
            provider__workspace_id=workspace_id,
            provider__is_active=True,
            location__workspace_id=workspace_id,
            location__is_active=True,
            service__workspace_id=workspace_id,
            service__is_active=True,
        )
        .order_by()
        .values_list("location__time_zone", flat=True)
        .first()
    )
    if zone is None:
        raise ScheduleNotFound
    row = ProviderSchedule.objects.filter(**pair).first()
    return zone, row


def read_weekly_schedule(workspace_id, provider_id, location_id, *, breaks=False):
    field = "weekly_breaks" if breaks else "weekly_hours"
    zone, row = weekly_schedule_context(workspace_id, provider_id, location_id)
    return {
        "provider_id": str(provider_id),
        "location_id": str(location_id),
        "time_zone": zone,
        "version": row.version if row else 0,
        field: getattr(row, field) if row else [],
    }


@contextmanager
def map_schedule_dependencies():
    try:
        yield
    except WorkspaceUnavailable as error:
        raise Unavailable(error.retry_after) from error
    except (DependencyUnavailable, OperationalError, InterfaceError) as error:
        raise Unavailable from error


def require_version(expected_etag, version):
    if expected_etag is None:
        raise SchedulePreconditionRequired
    try:
        expected_version = 0 if expected_etag == '"v0"' else parse_etag(expected_etag)
        if expected_version == "*":
            raise ValueError
    except ValueError as error:
        raise ScheduleValidation("if_match") from error
    if expected_version != version:
        raise StaleSchedule


class ScheduleService:
    def __init__(self, current_account_id, locked_account_id, admission, locks):
        self.current_account_id = current_account_id
        self.locked_account_id = locked_account_id
        self.admission = admission
        self.locks = locks

    def _authorize(self, actor, workspace_id, *, write, lock=False):
        if isinstance(actor, CredentialActor):
            if lock and not lock_workspace(workspace_id):
                raise ScheduleNotFound
            require_active_credential(
                actor.credential_id,
                workspace_id,
                "catalog:write" if write else "catalog:read",
                lock=lock,
            )
            return "api_credential", actor.credential_id
        account = (
            self.locked_account_id(actor.token) if lock else self.current_account_id(actor.token)
        )
        member = owner_membership_for(
            account, workspace_id, WRITE_SCHEDULES if write else READ_SCHEDULES, lock=lock
        )
        if member is None:
            raise ScheduleNotFound
        if not lock:
            decision = self.admission.admit(
                "write" if write else "read", account, workspace_id, actor.source
            )
            if not decision.allowed:
                raise RateLimited(decision.retry_after)
        return "member", member

    def require_read(self, actor, workspace_id):
        if isinstance(actor, CredentialActor):
            require_active_credential(actor.credential_id, workspace_id, "catalog:read", lock=False)
            require_module_access(workspace_id, APPOINTMENT_BOOKING)
            return WORKSPACE_WIDE_SCOPE
        account = self.current_account_id(actor.token)
        scope = resolve_membership_scope(account, workspace_id, READ_SCHEDULES)
        if scope is None:
            raise ScheduleNotFound
        decision = self.admission.admit("read", account, workspace_id, actor.source)
        if not decision.allowed:
            raise RateLimited(decision.retry_after)
        require_module_access(workspace_id, APPOINTMENT_BOOKING)
        return scope

    def ensure_location_in_scope(self, scope, workspace_id, location_id):
        if scope.is_workspace_wide:
            return
        loc = (
            Location.objects.filter(workspace_id=workspace_id, pk=location_id)
            .values("branch_id", "department_id")
            .first()
        )
        if loc is None or not scope_allows_target(
            scope, branch_id=loc["branch_id"], department_id=loc["department_id"]
        ):
            raise ScheduleNotFound

    @contextmanager
    def locked_write(self, actor, workspace_id):
        self._authorize(actor, workspace_id, write=True)
        with transaction.atomic(durable=True):
            self.locks.set_timeout()
            identity = self._authorize(actor, workspace_id, write=True, lock=True)
            require_module_access(workspace_id, APPOINTMENT_BOOKING)
            yield identity

    @map_schedule_dependencies()
    def read(self, actor, workspace_id, provider_id, location_id, *, breaks=False):
        scope = self.require_read(actor, workspace_id)
        self.ensure_location_in_scope(scope, workspace_id, location_id)
        return read_weekly_schedule(workspace_id, provider_id, location_id, breaks=breaks)

    @map_schedule_dependencies()
    def replace(
        self,
        actor,
        workspace_id,
        provider_id,
        location_id,
        payload,
        expected_etag,
        request_id,
        *,
        breaks=False,
    ):
        field = "weekly_breaks" if breaks else "weekly_hours"
        with self.locked_write(actor, workspace_id) as (actor_type, actor_id):
            snapshot = read_weekly_schedule(workspace_id, provider_id, location_id, breaks=breaks)
            require_version(expected_etag, snapshot["version"])
            try:
                hours = normalize_weekly_hours(payload, field=field)
            except ValueError as error:
                raise ScheduleValidation(str(error)) from error
            if hours == snapshot[field]:
                return snapshot

            next_version = snapshot["version"] + 1
            now = timezone.now()
            row, _ = ProviderSchedule.objects.update_or_create(
                workspace_id=workspace_id,
                provider_id=provider_id,
                location_id=location_id,
                defaults={"version": next_version, field: hours, "updated_at": now},
            )
            record_event(
                workspace_id=workspace_id,
                event_type="schedule.updated",
                occurred_at=now,
                request_id=request_id,
                actor_type=actor_type,
                actor_id=actor_id,
                data={
                    "object": "schedule",
                    "id": str(row.pk),
                    "provider_id": str(provider_id),
                    "location_id": str(location_id),
                    "version": next_version,
                    "updated_at": now.isoformat().replace("+00:00", "Z"),
                },
            )
            return {**snapshot, "version": next_version, field: hours}
