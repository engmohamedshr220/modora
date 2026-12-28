"""Application service for cross-workspace free/busy sharing grants (P13.02)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from uuid import UUID

from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from apps.booking.application.authority import BookingNotFound, map_booking_dependencies
from apps.booking.domain.coordination import merge_half_open_intervals, validate_coordination_range
from apps.booking.domain.free_busy import (
    can_accept_grant,
    can_revoke_grant,
    is_grant_effective,
    validate_grant_create,
)
from apps.booking.models import Appointment, FreeBusyGrant
from apps.catalog.application.providers import (
    provider_status_in_workspace,
    shared_provider_context,
)
from apps.catalog.application.resources import resource_status_in_workspace
from apps.catalog.domain.profile import format_etag, parse_etag
from apps.integrations.application.events import record_event
from apps.integrations.application.idempotency import IdempotencyScope
from apps.workspaces.application.audit import record_free_busy_audit
from apps.workspaces.application.entitlements import require_module_access
from apps.workspaces.application.permissions import workspace_exists
from apps.workspaces.domain.entitlements import APPOINTMENT_BOOKING, RESOURCE_MANAGEMENT
from apps.workspaces.domain.permissions import (
    MANAGE_FREE_BUSY_GRANTS,
    READ_APPOINTMENTS,
    READ_FREE_BUSY_GRANTS,
)
from modora.api.pagination import SignedCursorCodec

_GRANT_CURSOR = SignedCursorCodec("booking.free_busy_grants.cursor")


class FreeBusyValidation(Exception):
    def __init__(self, errors):
        self.errors = list(errors)
        super().__init__("Free/busy validation failed.")


class FreeBusyConflict(Exception):
    pass


class FreeBusyStateConflict(Exception):
    pass


class FreeBusyPreconditionRequired(Exception):
    pass


class StaleFreeBusyGrant(Exception):
    pass


@dataclass(frozen=True)
class FreeBusyGrantSnapshot:
    body: dict
    etag: str


@dataclass(frozen=True)
class FreeBusyGrantPage:
    results: tuple[dict, ...]
    next: str | None
    previous: str | None


@dataclass(frozen=True)
class CrossWorkspaceFreeBusyQuery:
    grant_id: UUID
    start_date: date
    end_date: date


def _iso_utc(dt: datetime) -> str:
    return dt.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _subject_pair(grant: FreeBusyGrant) -> tuple[str, UUID]:
    if grant.provider_id is not None:
        return "provider", grant.provider_id
    return "resource", grant.resource_id


def _grant_body(grant: FreeBusyGrant, current_workspace_id: UUID) -> dict:
    subject_type, subject_id = _subject_pair(grant)
    direction = "outgoing" if grant.source_workspace_id == current_workspace_id else "incoming"
    return {
        "id": str(grant.pk),
        "source_workspace_id": str(grant.source_workspace_id),
        "target_workspace_id": str(grant.target_workspace_id),
        "direction": direction,
        "subject_type": subject_type,
        "subject_id": str(subject_id),
        "status": grant.status,
        "expires_at": _iso_utc(grant.expires_at) if grant.expires_at is not None else None,
        "accepted_at": _iso_utc(grant.accepted_at) if grant.accepted_at is not None else None,
        "revoked_at": _iso_utc(grant.revoked_at) if grant.revoked_at is not None else None,
        "version": grant.version,
        "created_at": _iso_utc(grant.created_at),
        "updated_at": _iso_utc(grant.updated_at),
    }


def _grant_snapshot(grant: FreeBusyGrant, current_workspace_id: UUID) -> FreeBusyGrantSnapshot:
    return FreeBusyGrantSnapshot(
        _grant_body(grant, current_workspace_id), format_etag(grant.version)
    )


def _parse_expected_version(expected_etag: str | None) -> int:
    if expected_etag is None:
        raise FreeBusyPreconditionRequired
    try:
        parsed = parse_etag(expected_etag)
    except ValueError as err:
        raise FreeBusyValidation([("if_match", "invalid")]) from err
    if parsed == "*":
        raise FreeBusyValidation([("if_match", "invalid")])
    return parsed


def _emit_grant_event_and_audit(
    grant: FreeBusyGrant,
    *,
    acting_workspace_id: UUID,
    action: str,
    request_id,
    actor_type: str,
    actor_id: UUID,
):
    subject_type, subject_id = _subject_pair(grant)
    occurred_at = grant.updated_at
    record_event(
        workspace_id=acting_workspace_id,
        event_type=action,
        version=1,
        occurred_at=occurred_at,
        request_id=request_id,
        actor_type=actor_type,
        actor_id=actor_id,
        data={
            "object": "free_busy_grant",
            "id": str(grant.pk),
            "source_workspace_id": str(grant.source_workspace_id),
            "target_workspace_id": str(grant.target_workspace_id),
            "subject_type": subject_type,
            "subject_id": str(subject_id),
            "status": grant.status,
            "expires_at": _iso_utc(grant.expires_at) if grant.expires_at is not None else None,
            "version": grant.version,
            "updated_at": _iso_utc(occurred_at),
        },
    )
    record_free_busy_audit(
        acting_workspace_id,
        actor_id,
        action=action,
        occurred_at=occurred_at,
        request_id=request_id,
        metadata={
            "grant_id": str(grant.pk),
            "source_workspace_id": str(grant.source_workspace_id),
            "target_workspace_id": str(grant.target_workspace_id),
            "subject_type": subject_type,
            "subject_id": str(subject_id),
            "status": grant.status,
            "version": grant.version,
            "actor_type": actor_type,
        },
    )


def _paginate_grants(qs, workspace_id: UUID, limit: int, cursor: str | None):
    direction = None
    if cursor is not None:
        try:
            direction, anchor_created_at, anchor_id = _GRANT_CURSOR.decode(cursor, workspace_id)
        except ValueError as err:
            raise FreeBusyValidation([("cursor", "invalid")]) from err
        if direction == "next":
            qs = qs.filter(
                Q(created_at__gt=anchor_created_at)
                | Q(created_at=anchor_created_at, id__gt=anchor_id)
            ).order_by("created_at", "id")
        else:
            qs = qs.filter(
                Q(created_at__lt=anchor_created_at)
                | Q(created_at=anchor_created_at, id__lt=anchor_id)
            ).order_by("-created_at", "-id")
    else:
        qs = qs.order_by("created_at", "id")

    rows = list(qs[: limit + 1])
    has_more = len(rows) > limit
    if has_more:
        rows = rows[:limit]
    if direction == "previous":
        rows.reverse()
    if not rows:
        return [], None, None

    first, last = rows[0], rows[-1]
    if direction == "previous":
        has_next, has_previous = True, has_more
    else:
        has_next, has_previous = has_more, direction == "next"

    next_cursor = (
        _GRANT_CURSOR.encode(workspace_id, "next", last.created_at, last.pk) if has_next else None
    )
    prev_cursor = (
        _GRANT_CURSOR.encode(workspace_id, "previous", first.created_at, first.pk)
        if has_previous
        else None
    )
    return rows, next_cursor, prev_cursor


class FreeBusyService:
    def __init__(self, authority, locks, idempotency, clock=None):
        self.authority = authority
        self.locks = locks
        self.idempotency = idempotency
        self.clock = clock or timezone.now

    @map_booking_dependencies()
    def list_grants(
        self,
        actor,
        workspace_id: UUID,
        *,
        limit: int = 25,
        cursor: str | None = None,
        direction: str | None = None,
        status: str | None = None,
        subject_type: str | None = None,
    ) -> FreeBusyGrantPage:
        self.authority.authorize(
            actor, workspace_id, READ_FREE_BUSY_GRANTS, credential_scope="appointments:read"
        )
        require_module_access(workspace_id, APPOINTMENT_BOOKING)

        if direction == "outgoing":
            qs = FreeBusyGrant.objects.filter(source_workspace_id=workspace_id)
        elif direction == "incoming":
            qs = FreeBusyGrant.objects.filter(target_workspace_id=workspace_id)
        else:
            qs = FreeBusyGrant.objects.filter(
                Q(source_workspace_id=workspace_id) | Q(target_workspace_id=workspace_id)
            )

        if status is not None:
            qs = qs.filter(status=status)
        if subject_type == "provider":
            qs = qs.filter(provider_id__isnull=False)
        elif subject_type == "resource":
            qs = qs.filter(resource_id__isnull=False)

        rows, next_cursor, prev_cursor = _paginate_grants(qs, workspace_id, limit, cursor)
        return FreeBusyGrantPage(
            results=tuple(_grant_body(row, workspace_id) for row in rows),
            next=next_cursor,
            previous=prev_cursor,
        )

    @map_booking_dependencies()
    def get_grant(self, actor, workspace_id: UUID, grant_id: UUID) -> FreeBusyGrantSnapshot:
        self.authority.authorize(
            actor, workspace_id, READ_FREE_BUSY_GRANTS, credential_scope="appointments:read"
        )
        require_module_access(workspace_id, APPOINTMENT_BOOKING)
        grant = (
            FreeBusyGrant.objects.filter(pk=grant_id)
            .filter(Q(source_workspace_id=workspace_id) | Q(target_workspace_id=workspace_id))
            .first()
        )
        if grant is None:
            raise BookingNotFound
        return _grant_snapshot(grant, workspace_id)

    @map_booking_dependencies()
    def create_grant(
        self,
        actor,
        workspace_id: UUID,
        values: dict,
        request_id,
        *,
        idempotency_key: str | None = None,
    ) -> tuple[FreeBusyGrantSnapshot, bool]:
        actor_type, actor_id = self.authority.authorize(
            actor,
            workspace_id,
            MANAGE_FREE_BUSY_GRANTS,
            write=True,
            credential_scope="appointments:write",
        )
        require_module_access(workspace_id, APPOINTMENT_BOOKING)

        now = self.clock()
        normalized, errors = validate_grant_create(
            values, source_workspace_id=workspace_id, now=now
        )
        if errors:
            raise FreeBusyValidation(errors)

        subject_type = normalized["subject_type"]
        if subject_type == "resource":
            require_module_access(workspace_id, RESOURCE_MANAGEMENT)

        target_workspace_id = normalized["target_workspace_id"]
        subject_id = normalized["subject_id"]
        expires_at = normalized["expires_at"]

        def _apply() -> FreeBusyGrantSnapshot:
            self.locks.set_timeout()
            locked_actor_type, locked_actor_id = self.authority.authorize(
                actor,
                workspace_id,
                MANAGE_FREE_BUSY_GRANTS,
                write=True,
                lock=True,
                credential_scope="appointments:write",
            )
            require_module_access(workspace_id, APPOINTMENT_BOOKING)
            if subject_type == "resource":
                require_module_access(workspace_id, RESOURCE_MANAGEMENT)

            if not workspace_exists(target_workspace_id):
                raise FreeBusyValidation([("target_workspace_id", "invalid")])

            if subject_type == "provider":
                status = provider_status_in_workspace(workspace_id, subject_id)
                prov_id, res_id = subject_id, None
            else:
                status = resource_status_in_workspace(workspace_id, subject_id)
                prov_id, res_id = None, subject_id

            if status is None:
                raise BookingNotFound
            if status != "active":
                raise FreeBusyConflict

            create_now = self.clock()
            try:
                grant = FreeBusyGrant.objects.create(
                    source_workspace_id=workspace_id,
                    target_workspace_id=target_workspace_id,
                    provider_id=prov_id,
                    resource_id=res_id,
                    status=FreeBusyGrant.Status.PENDING,
                    expires_at=expires_at,
                    version=1,
                    created_at=create_now,
                    updated_at=create_now,
                )
            except IntegrityError as err:
                raise FreeBusyConflict from err

            _emit_grant_event_and_audit(
                grant,
                acting_workspace_id=workspace_id,
                action="free_busy_grant.created",
                request_id=request_id,
                actor_type=locked_actor_type,
                actor_id=locked_actor_id,
            )
            return _grant_snapshot(grant, workspace_id)

        if idempotency_key is None:
            with transaction.atomic(durable=True):
                return _apply(), False

        scope = IdempotencyScope(
            workspace_id=workspace_id,
            caller_type=actor_type,
            caller_id=actor_id,
            operation="booking.free_busy_grants.create",
            method="POST",
            route="/v1/free_busy_grants",
        )
        fingerprint = {
            "target_workspace_id": str(target_workspace_id),
            "subject_type": subject_type,
            "subject_id": str(subject_id),
            "expires_at": _iso_utc(expires_at) if expires_at is not None else None,
        }
        outcome = self.idempotency.run_atomic(
            scope,
            idempotency_key,
            fingerprint,
            lambda: (201, {"body": (snap := _apply()).body, "etag": snap.etag}),
        )
        return FreeBusyGrantSnapshot(outcome.body["body"], outcome.body["etag"]), outcome.replayed

    @map_booking_dependencies()
    def accept_grant(
        self,
        actor,
        workspace_id: UUID,
        grant_id: UUID,
        expected_etag: str | None,
        request_id,
        *,
        idempotency_key: str | None = None,
    ) -> tuple[FreeBusyGrantSnapshot, bool]:
        actor_type, actor_id = self.authority.authorize(
            actor,
            workspace_id,
            MANAGE_FREE_BUSY_GRANTS,
            write=True,
            credential_scope="appointments:write",
        )
        require_module_access(workspace_id, APPOINTMENT_BOOKING)
        expected_version = _parse_expected_version(expected_etag)

        def _apply() -> FreeBusyGrantSnapshot:
            self.locks.set_timeout()
            # Lock ONLY the acting target_workspace (never source_workspace).
            locked_actor_type, locked_actor_id = self.authority.authorize(
                actor,
                workspace_id,
                MANAGE_FREE_BUSY_GRANTS,
                write=True,
                lock=True,
                credential_scope="appointments:write",
            )
            require_module_access(workspace_id, APPOINTMENT_BOOKING)

            grant = (
                FreeBusyGrant.objects.select_for_update()
                .filter(pk=grant_id, target_workspace_id=workspace_id)
                .first()
            )
            if grant is None:
                raise BookingNotFound
            if grant.version != expected_version:
                raise StaleFreeBusyGrant

            now = self.clock()
            if not can_accept_grant(grant.status, grant.expires_at, now):
                raise FreeBusyStateConflict

            grant.status = FreeBusyGrant.Status.ACTIVE
            grant.accepted_at = now
            grant.version += 1
            grant.updated_at = max(now, grant.updated_at + timedelta(microseconds=1))
            grant.save(update_fields=["status", "accepted_at", "version", "updated_at"])

            _emit_grant_event_and_audit(
                grant,
                acting_workspace_id=workspace_id,
                action="free_busy_grant.accepted",
                request_id=request_id,
                actor_type=locked_actor_type,
                actor_id=locked_actor_id,
            )
            return _grant_snapshot(grant, workspace_id)

        if idempotency_key is None:
            with transaction.atomic(durable=True):
                return _apply(), False

        scope = IdempotencyScope(
            workspace_id=workspace_id,
            caller_type=actor_type,
            caller_id=actor_id,
            operation="booking.free_busy_grants.accept",
            method="POST",
            route=f"/v1/free_busy_grants/{grant_id}/accept",
        )
        outcome = self.idempotency.run_atomic(
            scope,
            idempotency_key,
            {"grant_id": str(grant_id), "if_match": expected_etag},
            lambda: (200, {"body": (snap := _apply()).body, "etag": snap.etag}),
        )
        return FreeBusyGrantSnapshot(outcome.body["body"], outcome.body["etag"]), outcome.replayed

    @map_booking_dependencies()
    def revoke_grant(
        self,
        actor,
        workspace_id: UUID,
        grant_id: UUID,
        expected_etag: str | None,
        request_id,
        *,
        idempotency_key: str | None = None,
    ) -> tuple[FreeBusyGrantSnapshot, bool]:
        actor_type, actor_id = self.authority.authorize(
            actor,
            workspace_id,
            MANAGE_FREE_BUSY_GRANTS,
            write=True,
            credential_scope="appointments:write",
        )
        require_module_access(workspace_id, APPOINTMENT_BOOKING)
        expected_version = _parse_expected_version(expected_etag)

        def _apply() -> FreeBusyGrantSnapshot:
            self.locks.set_timeout()
            # Lock ONLY the acting workspace (never the partner workspace).
            locked_actor_type, locked_actor_id = self.authority.authorize(
                actor,
                workspace_id,
                MANAGE_FREE_BUSY_GRANTS,
                write=True,
                lock=True,
                credential_scope="appointments:write",
            )
            require_module_access(workspace_id, APPOINTMENT_BOOKING)

            grant = (
                FreeBusyGrant.objects.select_for_update()
                .filter(pk=grant_id)
                .filter(Q(source_workspace_id=workspace_id) | Q(target_workspace_id=workspace_id))
                .first()
            )
            if grant is None:
                raise BookingNotFound
            if grant.version != expected_version:
                raise StaleFreeBusyGrant
            if not can_revoke_grant(grant.status):
                raise FreeBusyStateConflict

            now = self.clock()
            grant.status = FreeBusyGrant.Status.REVOKED
            grant.revoked_at = now
            grant.revoked_by_workspace_id = workspace_id
            grant.version += 1
            grant.updated_at = max(now, grant.updated_at + timedelta(microseconds=1))
            grant.save(
                update_fields=[
                    "status",
                    "revoked_at",
                    "revoked_by_workspace_id",
                    "version",
                    "updated_at",
                ]
            )

            _emit_grant_event_and_audit(
                grant,
                acting_workspace_id=workspace_id,
                action="free_busy_grant.revoked",
                request_id=request_id,
                actor_type=locked_actor_type,
                actor_id=locked_actor_id,
            )
            return _grant_snapshot(grant, workspace_id)

        if idempotency_key is None:
            with transaction.atomic(durable=True):
                return _apply(), False

        scope = IdempotencyScope(
            workspace_id=workspace_id,
            caller_type=actor_type,
            caller_id=actor_id,
            operation="booking.free_busy_grants.revoke",
            method="POST",
            route=f"/v1/free_busy_grants/{grant_id}/revoke",
        )
        outcome = self.idempotency.run_atomic(
            scope,
            idempotency_key,
            {"grant_id": str(grant_id), "if_match": expected_etag},
            lambda: (200, {"body": (snap := _apply()).body, "etag": snap.etag}),
        )
        return FreeBusyGrantSnapshot(outcome.body["body"], outcome.body["etag"]), outcome.replayed

    @map_booking_dependencies()
    def query_free_busy(
        self, actor, workspace_id: UUID, query: CrossWorkspaceFreeBusyQuery
    ) -> dict:
        try:
            start_date, end_date = validate_coordination_range(query.start_date, query.end_date)
        except ValueError as err:
            raise FreeBusyValidation([("date_range", "invalid")]) from err

        self.authority.authorize(
            actor, workspace_id, READ_APPOINTMENTS, credential_scope="appointments:read"
        )
        require_module_access(workspace_id, APPOINTMENT_BOOKING)

        env_start = datetime.combine(start_date, time(0, 0), tzinfo=UTC)
        env_end = datetime.combine(end_date + timedelta(days=1), time(0, 0), tzinfo=UTC)
        # Serialize the grant check and read with revocation. Do not hold a workspace
        # lock here: the grantor's revoke path locks its workspace before this row.
        with transaction.atomic():
            grant = (
                FreeBusyGrant.objects.select_for_update()
                .filter(
                    pk=query.grant_id,
                    target_workspace_id=workspace_id,
                )
                .first()
            )
            now = self.clock()
            if grant is None or not is_grant_effective(grant.status, grant.expires_at, now):
                raise BookingNotFound
            active_status_q = Q(
                status__in=(Appointment.Status.CONFIRMED, Appointment.Status.CHECKED_IN)
            ) | Q(status=Appointment.Status.REQUESTED, approval_expires_at__gt=now)
            if grant.provider_id is not None:
                _, shared_ids = shared_provider_context(
                    grant.source_workspace_id, grant.provider_id
                )
                raw_intervals = list(
                    Appointment.objects.filter(
                        active_status_q,
                        provider_id__in=shared_ids,
                        occupied_start__lt=env_end,
                        occupied_end__gt=env_start,
                    ).values_list("occupied_start", "occupied_end")
                )
            else:
                raw_intervals = list(
                    Appointment.objects.filter(
                        active_status_q,
                        workspace_id=grant.source_workspace_id,
                        resource_links__resource_id=grant.resource_id,
                        occupied_start__lt=env_end,
                        occupied_end__gt=env_start,
                    ).values_list("occupied_start", "occupied_end")
                )

            if not is_grant_effective(grant.status, grant.expires_at, self.clock()):
                raise BookingNotFound

        merged = merge_half_open_intervals(raw_intervals)
        subject_type, subject_id = _subject_pair(grant)
        return {
            "grant_id": str(grant.pk),
            "subject_type": subject_type,
            "subject_id": str(subject_id),
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
            "opaque_busy_intervals": [
                {
                    "occupied_start": _iso_utc(start),
                    "occupied_end": _iso_utc(end),
                    "reason": "unavailable",
                }
                for start, end in merged
            ],
        }
