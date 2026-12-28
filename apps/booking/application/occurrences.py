"""Application service for capacity Occurrence management and lifecycle (P8.01)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

from django.db import IntegrityError, InterfaceError, OperationalError, transaction
from django.db.models import Q
from django.utils import timezone

from apps.booking.application.authority import BookingNotFound, map_booking_dependencies
from apps.booking.domain.calendar import format_local_instant
from apps.booking.domain.occurrences import (
    OCCURRENCE_ACTIONS,
    format_etag,
    next_occurrence_status,
    parse_etag,
    resolve_occurrence_scope,
    validate_occurrence_create,
    validate_occurrence_patch,
    validate_occurrence_range,
    validate_occurrence_status_filter,
    validate_occurrence_window,
)
from apps.booking.models import Occurrence
from apps.catalog.application.capacity_offerings import (
    CapacityLocationInfo,
    CapacityProviderInfo,
    CapacityServiceInfo,
    get_active_capacity_location,
    get_active_capacity_provider,
    get_active_capacity_service,
    get_capacity_display_maps,
)
from apps.catalog.application.ports import Unavailable
from apps.integrations.application.events import record_occurrence_event
from apps.integrations.application.idempotency import IdempotencyScope
from apps.integrations.domain.credentials import CAPACITY_READ, CAPACITY_WRITE
from apps.workspaces.application.audit import record_occurrence_audit
from apps.workspaces.application.entitlements import require_module_access
from apps.workspaces.application.permissions import (
    scope_allows_target,
    scope_location_filter,
    validate_active_org_scope,
)
from apps.workspaces.application.ports import EntitlementRequired
from apps.workspaces.domain.audit import (
    OCCURRENCE_CANCELLED,
    OCCURRENCE_CAPACITY_CHANGED,
    OCCURRENCE_CLOSED,
    OCCURRENCE_CREATED,
    OCCURRENCE_REOPENED,
    OCCURRENCE_UPDATED,
)
from apps.workspaces.domain.entitlements import CAPACITY_BOOKING
from apps.workspaces.domain.permissions import READ_OCCURRENCES, WRITE_OCCURRENCES
from modora.api.pagination import SignedCursorCodec

_CURSOR_CODEC = SignedCursorCodec("booking.occurrences.cursor")
_ACTION_EVENT = {
    "close": OCCURRENCE_CLOSED,
    "reopen": OCCURRENCE_REOPENED,
    "cancel": OCCURRENCE_CANCELLED,
}
_UNIQUE_CODE_CONSTRAINT = "booking_occ_unique_ws_code"


class OccurrenceNotFound(Exception):
    pass


class OccurrenceValidation(Exception):
    def __init__(self, errors: list[tuple[str, str]]):
        super().__init__("validation_error")
        self.errors = errors


class OccurrenceConflict(Exception):
    pass


class OccurrenceStateConflict(Exception):
    pass


class StaleOccurrence(Exception):
    pass


class OccurrencePreconditionRequired(Exception):
    pass


class OccurrenceEntitlementRequired(Exception):
    pass


@dataclass(frozen=True)
class OccurrenceSnapshot:
    body: dict
    etag: str


@dataclass(frozen=True)
class OccurrencePage:
    results: list[dict]
    next: str | None
    previous: str | None


@dataclass(frozen=True)
class OccurrenceCapacityInfo:
    id: UUID
    workspace_id: UUID
    service_id: UUID
    location_id: UUID
    provider_id: UUID | None
    branch_id: UUID | None
    department_id: UUID | None
    time_zone: str
    starts_at: datetime
    ends_at: datetime
    total_capacity: int
    reserved_quantity: int
    remaining_capacity: int
    status: str
    is_public: bool
    version: int


def lock_occurrence_for_capacity(workspace_id: UUID, occurrence_id: UUID) -> Occurrence | None:
    """Lock and return an Occurrence row inside an active transaction for P8.02/P8.03."""
    return (
        Occurrence.objects.select_for_update()
        .filter(pk=occurrence_id, workspace_id=workspace_id)
        .first()
    )


def _utc_iso(value: datetime) -> str:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _monotonic_now(previous: datetime) -> datetime:
    now = timezone.now()
    if now <= previous:
        return previous + timedelta(microseconds=1)
    return now


def _is_unique_code_violation(error: IntegrityError) -> bool:
    message = str(error)
    if _UNIQUE_CODE_CONSTRAINT in message:
        return True
    cause = getattr(error, "__cause__", None)
    diag = getattr(cause, "diag", None)
    return getattr(diag, "constraint_name", None) == _UNIQUE_CODE_CONSTRAINT


def _serialize_occurrence(
    row: Occurrence,
    *,
    service: CapacityServiceInfo | None,
    location: CapacityLocationInfo | None,
    provider: CapacityProviderInfo | None,
) -> OccurrenceSnapshot:
    body = {
        "id": str(row.id),
        "workspace_id": str(row.workspace_id),
        "service_id": str(row.service_id),
        "service_name": dict(service.name) if service is not None else {},
        "location_id": str(row.location_id),
        "location_name": dict(location.name) if location is not None else {},
        "provider_id": str(row.provider_id) if row.provider_id is not None else None,
        "provider_name": (
            dict(provider.display_name)
            if row.provider_id is not None and provider is not None
            else None
        ),
        "title": dict(row.title or {}),
        "code": row.code,
        "time_zone": row.time_zone,
        "starts_at": _utc_iso(row.starts_at),
        "ends_at": _utc_iso(row.ends_at),
        "local_starts_at": format_local_instant(row.starts_at, row.time_zone),
        "local_ends_at": format_local_instant(row.ends_at, row.time_zone),
        "total_capacity": row.total_capacity,
        "reserved_quantity": row.reserved_quantity,
        "remaining_capacity": row.total_capacity - row.reserved_quantity,
        "status": row.status,
        "is_public": bool(row.is_public),
        "branch_id": str(row.branch_id) if row.branch_id is not None else None,
        "department_id": str(row.department_id) if row.department_id is not None else None,
        "version": row.version,
        "created_at": _utc_iso(row.created_at),
        "updated_at": _utc_iso(row.updated_at),
    }
    return OccurrenceSnapshot(body=body, etag=format_etag(row.version))


def _snapshot_from_row(row: Occurrence) -> OccurrenceSnapshot:
    service_map, location_map, provider_map = get_capacity_display_maps(
        row.workspace_id,
        service_ids=[row.service_id],
        location_ids=[row.location_id],
        provider_ids=[row.provider_id] if row.provider_id is not None else [],
    )
    return _serialize_occurrence(
        row,
        service=service_map.get(row.service_id),
        location=location_map.get(row.location_id),
        provider=provider_map.get(row.provider_id) if row.provider_id is not None else None,
    )


def _audit_metadata(
    row: Occurrence,
    *,
    actor_type: str,
    previous_status: str | None = None,
    previous_total_capacity: int | None = None,
) -> dict:
    if previous_total_capacity is not None:
        return {
            "occurrence_id": str(row.id),
            "service_id": str(row.service_id),
            "location_id": str(row.location_id),
            "previous_total_capacity": previous_total_capacity,
            "total_capacity": row.total_capacity,
            "reserved_quantity": row.reserved_quantity,
            "status": row.status,
            "branch_id": str(row.branch_id) if row.branch_id is not None else None,
            "department_id": str(row.department_id) if row.department_id is not None else None,
            "actor_type": actor_type,
        }
    if previous_status is not None:
        return {
            "occurrence_id": str(row.id),
            "service_id": str(row.service_id),
            "location_id": str(row.location_id),
            "previous_status": previous_status,
            "status": row.status,
            "total_capacity": row.total_capacity,
            "reserved_quantity": row.reserved_quantity,
            "branch_id": str(row.branch_id) if row.branch_id is not None else None,
            "department_id": str(row.department_id) if row.department_id is not None else None,
            "actor_type": actor_type,
        }
    return {
        "occurrence_id": str(row.id),
        "service_id": str(row.service_id),
        "location_id": str(row.location_id),
        "provider_id": str(row.provider_id) if row.provider_id is not None else None,
        "code": row.code,
        "status": row.status,
        "total_capacity": row.total_capacity,
        "reserved_quantity": row.reserved_quantity,
        "is_public": bool(row.is_public),
        "branch_id": str(row.branch_id) if row.branch_id is not None else None,
        "department_id": str(row.department_id) if row.department_id is not None else None,
        "actor_type": actor_type,
    }


def _emit_event_and_audit(
    row: Occurrence,
    *,
    event_type: str,
    actor_type: str,
    actor_id: UUID,
    request_id: str | None,
    previous_status: str | None = None,
    previous_total_capacity: int | None = None,
) -> None:
    record_occurrence_event(
        workspace_id=row.workspace_id,
        event_type=event_type,
        occurrence_id=row.id,
        service_id=row.service_id,
        location_id=row.location_id,
        provider_id=row.provider_id,
        code=row.code,
        time_zone=row.time_zone,
        starts_at=row.starts_at,
        ends_at=row.ends_at,
        total_capacity=row.total_capacity,
        reserved_quantity=row.reserved_quantity,
        status=row.status,
        is_public=row.is_public,
        branch_id=row.branch_id,
        department_id=row.department_id,
        updated_at=row.updated_at,
        request_id=request_id,
        actor_type=actor_type,
        actor_id=actor_id,
        previous_status=previous_status,
        previous_total_capacity=previous_total_capacity,
    )
    record_occurrence_audit(
        row.workspace_id,
        actor_id,
        action=event_type,
        occurred_at=row.updated_at,
        metadata=_audit_metadata(
            row,
            actor_type=actor_type,
            previous_status=previous_status,
            previous_total_capacity=previous_total_capacity,
        ),
        request_id=request_id,
    )


def _check_expected_etag(expected_etag: str | None, version: int, *, required: bool) -> None:
    if expected_etag is None:
        if required:
            raise OccurrencePreconditionRequired
        return
    try:
        parsed = parse_etag(expected_etag)
    except ValueError as error:
        raise OccurrenceValidation([("if_match", "invalid")]) from error
    if parsed == "*":
        raise OccurrenceValidation([("if_match", "invalid")])
    if parsed != version:
        raise StaleOccurrence


def _fingerprint_create(values: dict) -> dict:
    return {
        "service_id": str(values["service_id"]),
        "location_id": str(values["location_id"]),
        "provider_id": str(values["provider_id"]) if values["provider_id"] is not None else None,
        "title": values["title"],
        "code": values["code"],
        "starts_at": _utc_iso(values["starts_at"]),
        "ends_at": _utc_iso(values["ends_at"]) if values["ends_at"] is not None else None,
        "total_capacity": values["total_capacity"],
        "is_public": values["is_public"],
        **(
            {
                "branch_id": str(values["branch_id"]) if values["branch_id"] is not None else None,
            }
            if "branch_id" in values
            else {}
        ),
        **(
            {
                "department_id": (
                    str(values["department_id"]) if values["department_id"] is not None else None
                ),
            }
            if "department_id" in values
            else {}
        ),
    }


def _fingerprint_patch(values: dict, expected_etag: str) -> dict:
    payload: dict = {"if_match": expected_etag}
    for key, val in values.items():
        if key in ("starts_at", "ends_at") and val is not None:
            payload[key] = _utc_iso(val)
        elif isinstance(val, UUID):
            payload[key] = str(val)
        else:
            payload[key] = val
    return payload


def _parse_filter_uuid(raw: str | None, field: str) -> UUID | None:
    if raw is None:
        return None
    try:
        parsed = UUID(raw)
    except (ValueError, TypeError) as error:
        raise OccurrenceValidation([(field, "invalid")]) from error
    if str(parsed) != raw:
        raise OccurrenceValidation([(field, "invalid")])
    return parsed


class OccurrenceService:
    def __init__(self, authority, locks, idempotency):
        self.authority = authority
        self.locks = locks
        self.idempotency = idempotency

    def _require_entitlement(self, workspace_id: UUID) -> None:
        try:
            require_module_access(workspace_id, CAPACITY_BOOKING)
        except EntitlementRequired as error:
            raise OccurrenceEntitlementRequired from error

    def _authorize_read(self, actor, workspace_id: UUID):
        try:
            actor_type, actor_id, scope = self.authority.authorize_scoped(
                actor,
                workspace_id,
                READ_OCCURRENCES,
                write=False,
                lock=False,
                credential_scope=CAPACITY_READ,
            )
        except BookingNotFound as error:
            raise OccurrenceNotFound from error
        self._require_entitlement(workspace_id)
        return actor_type, actor_id, scope

    def _admit_write(self, actor, workspace_id: UUID) -> None:
        try:
            self.authority.authorize_scoped(
                actor,
                workspace_id,
                WRITE_OCCURRENCES,
                write=True,
                lock=False,
                credential_scope=CAPACITY_WRITE,
            )
        except BookingNotFound as error:
            raise OccurrenceNotFound from error
        self._require_entitlement(workspace_id)

    def _authorize_write(self, actor, workspace_id: UUID):
        self.locks.set_timeout()
        try:
            actor_type, actor_id, scope = self.authority.authorize_scoped(
                actor,
                workspace_id,
                WRITE_OCCURRENCES,
                write=True,
                lock=True,
                credential_scope=CAPACITY_WRITE,
            )
        except BookingNotFound as error:
            raise OccurrenceNotFound from error
        self._require_entitlement(workspace_id)
        return actor_type, actor_id, scope

    def list(
        self,
        actor,
        workspace_id: UUID,
        *,
        limit: int = 25,
        cursor: str | None = None,
        filters: dict | None = None,
    ) -> OccurrencePage:
        with map_booking_dependencies():
            _, _, scope = self._authorize_read(actor, workspace_id)
            active_filters = filters or {}
            qs = Occurrence.objects.filter(workspace_id=workspace_id).filter(
                scope_location_filter(scope)
            )

            service_id = _parse_filter_uuid(active_filters.get("service_id"), "service_id")
            if service_id is not None:
                qs = qs.filter(service_id=service_id)
            location_id = _parse_filter_uuid(active_filters.get("location_id"), "location_id")
            if location_id is not None:
                qs = qs.filter(location_id=location_id)
            provider_id = _parse_filter_uuid(active_filters.get("provider_id"), "provider_id")
            if provider_id is not None:
                qs = qs.filter(provider_id=provider_id)
            branch_id = _parse_filter_uuid(active_filters.get("branch_id"), "branch_id")
            if branch_id is not None:
                qs = qs.filter(branch_id=branch_id)
            department_id = _parse_filter_uuid(active_filters.get("department_id"), "department_id")
            if department_id is not None:
                qs = qs.filter(department_id=department_id)

            raw_status = active_filters.get("status")
            if raw_status is not None:
                try:
                    qs = qs.filter(status=validate_occurrence_status_filter(raw_status))
                except ValueError as error:
                    raise OccurrenceValidation([("status", "invalid")]) from error

            starts_from_raw = active_filters.get("starts_from")
            starts_to_raw = active_filters.get("starts_to")
            try:
                starts_from, starts_to = validate_occurrence_range(starts_from_raw, starts_to_raw)
            except ValueError as error:
                raise OccurrenceValidation([(str(error), "invalid")]) from error
            if starts_from is not None and starts_to is not None:
                qs = qs.filter(starts_at__gte=starts_from, starts_at__lt=starts_to)

            direction = "next"
            if cursor is not None:
                try:
                    direction, cursor_ts, cursor_id = _CURSOR_CODEC.decode(cursor, workspace_id)
                except ValueError as error:
                    raise OccurrenceValidation([("cursor", "invalid")]) from error
                if direction == "next":
                    qs = qs.filter(
                        Q(starts_at__gt=cursor_ts) | Q(starts_at=cursor_ts, id__gt=cursor_id)
                    )
                else:
                    qs = qs.filter(
                        Q(starts_at__lt=cursor_ts) | Q(starts_at=cursor_ts, id__lt=cursor_id)
                    )

            if direction == "previous":
                rows = list(qs.order_by("-starts_at", "-id")[: limit + 1])
                has_more_before = len(rows) > limit
                rows = rows[:limit]
                rows.reverse()
                has_more_after = bool(rows)
            else:
                rows = list(qs.order_by("starts_at", "id")[: limit + 1])
                has_more_after = len(rows) > limit
                rows = rows[:limit]
                has_more_before = cursor is not None and bool(rows)

            next_cursor = (
                _CURSOR_CODEC.encode(workspace_id, "next", rows[-1].starts_at, rows[-1].id)
                if rows and has_more_after
                else None
            )
            previous_cursor = (
                _CURSOR_CODEC.encode(workspace_id, "previous", rows[0].starts_at, rows[0].id)
                if rows and has_more_before
                else None
            )

            if not rows:
                return OccurrencePage(results=[], next=None, previous=None)

            service_map, location_map, provider_map = get_capacity_display_maps(
                workspace_id,
                service_ids=[row.service_id for row in rows],
                location_ids=[row.location_id for row in rows],
                provider_ids=[row.provider_id for row in rows if row.provider_id is not None],
            )
            results = [
                _serialize_occurrence(
                    row,
                    service=service_map.get(row.service_id),
                    location=location_map.get(row.location_id),
                    provider=(
                        provider_map.get(row.provider_id) if row.provider_id is not None else None
                    ),
                ).body
                for row in rows
            ]
            return OccurrencePage(results=results, next=next_cursor, previous=previous_cursor)

    def read(self, actor, workspace_id: UUID, occurrence_id: UUID) -> OccurrenceSnapshot:
        with map_booking_dependencies():
            _, _, scope = self._authorize_read(actor, workspace_id)
            row = Occurrence.objects.filter(pk=occurrence_id, workspace_id=workspace_id).first()
            if row is None or not scope_allows_target(
                scope, branch_id=row.branch_id, department_id=row.department_id
            ):
                raise OccurrenceNotFound
            return _snapshot_from_row(row)

    def create(
        self,
        actor,
        workspace_id: UUID,
        data: dict,
        request_id: str | None,
        *,
        idempotency_key: str | None = None,
    ) -> tuple[OccurrenceSnapshot, bool]:
        with map_booking_dependencies():
            self._admit_write(actor, workspace_id)
            values, errors = validate_occurrence_create(data)
            if errors:
                raise OccurrenceValidation(errors)

            try:
                with transaction.atomic():
                    actor_type, actor_id, _ = self._authorize_write(actor, workspace_id)

                    def _execute() -> tuple[int, dict]:
                        service = get_active_capacity_service(workspace_id, values["service_id"])
                        if service is None:
                            raise OccurrenceValidation([("service_id", "invalid")])
                        location = get_active_capacity_location(workspace_id, values["location_id"])
                        if location is None:
                            raise OccurrenceValidation([("location_id", "invalid")])
                        provider = None
                        if values["provider_id"] is not None:
                            provider = get_active_capacity_provider(
                                workspace_id, values["provider_id"]
                            )
                            if provider is None:
                                raise OccurrenceValidation([("provider_id", "invalid")])

                        now = timezone.now()
                        starts_at = values["starts_at"]
                        ends_at = (
                            values["ends_at"]
                            if values["ends_at"] is not None
                            else starts_at + timedelta(minutes=service.duration_minutes)
                        )
                        try:
                            validate_occurrence_window(
                                starts_at, ends_at, now=now, require_future_start=True
                            )
                        except ValueError as err:
                            raise OccurrenceValidation([(str(err), "invalid")]) from err

                        try:
                            branch_id, department_id = resolve_occurrence_scope(
                                location_branch_id=location.branch_id,
                                location_department_id=location.department_id,
                                explicit_branch_present="branch_id" in values,
                                explicit_branch_id=values.get("branch_id"),
                                explicit_department_present="department_id" in values,
                                explicit_department_id=values.get("department_id"),
                            )
                        except ValueError as err:
                            raise OccurrenceValidation([(str(err), "invalid")]) from err

                        if not validate_active_org_scope(workspace_id, branch_id, department_id):
                            field = "department_id" if department_id is not None else "branch_id"
                            raise OccurrenceValidation([(field, "invalid")])

                        try:
                            with transaction.atomic():
                                row = Occurrence.objects.create(
                                    workspace_id=workspace_id,
                                    service_id=service.id,
                                    location_id=location.id,
                                    provider_id=provider.id if provider is not None else None,
                                    branch_id=branch_id,
                                    department_id=department_id,
                                    title=values["title"],
                                    code=values["code"],
                                    time_zone=location.time_zone,
                                    starts_at=starts_at,
                                    ends_at=ends_at,
                                    total_capacity=values["total_capacity"],
                                    reserved_quantity=0,
                                    status=Occurrence.Status.SCHEDULED,
                                    is_public=values["is_public"],
                                    version=1,
                                    created_at=now,
                                    updated_at=now,
                                )
                        except IntegrityError as error:
                            if _is_unique_code_violation(error):
                                raise OccurrenceConflict from error
                            raise

                        _emit_event_and_audit(
                            row,
                            event_type=OCCURRENCE_CREATED,
                            actor_type=actor_type,
                            actor_id=actor_id,
                            request_id=request_id,
                        )
                        snapshot = _serialize_occurrence(
                            row, service=service, location=location, provider=provider
                        )
                        return 201, snapshot.body

                    if idempotency_key is not None:
                        scope = IdempotencyScope(
                            workspace_id=workspace_id,
                            caller_type=actor_type,
                            caller_id=actor_id,
                            operation="booking.occurrences.create",
                            method="POST",
                            route="/v1/occurrences",
                        )
                        outcome = self.idempotency.run_atomic(
                            scope, idempotency_key, _fingerprint_create(values), _execute
                        )
                        return (
                            OccurrenceSnapshot(
                                body=outcome.body,
                                etag=format_etag(outcome.body["version"]),
                            ),
                            outcome.replayed,
                        )

                    _, body = _execute()
                    return OccurrenceSnapshot(body=body, etag=format_etag(body["version"])), False
            except (OperationalError, InterfaceError) as error:
                raise Unavailable from error

    def update(
        self,
        actor,
        workspace_id: UUID,
        occurrence_id: UUID,
        data: dict,
        expected_etag: str | None,
        request_id: str | None,
        *,
        idempotency_key: str | None = None,
    ) -> tuple[OccurrenceSnapshot, bool]:
        with map_booking_dependencies():
            self._admit_write(actor, workspace_id)
            if expected_etag is None:
                raise OccurrencePreconditionRequired
            try:
                parsed_etag = parse_etag(expected_etag)
            except ValueError as error:
                raise OccurrenceValidation([("if_match", "invalid")]) from error
            if parsed_etag == "*":
                raise OccurrenceValidation([("if_match", "invalid")])

            values, errors = validate_occurrence_patch(data)
            if errors:
                raise OccurrenceValidation(errors)

            try:
                with transaction.atomic():
                    actor_type, actor_id, _ = self._authorize_write(actor, workspace_id)

                    def _execute() -> tuple[int, dict]:
                        row = (
                            Occurrence.objects.select_for_update()
                            .filter(pk=occurrence_id, workspace_id=workspace_id)
                            .first()
                        )
                        if row is None:
                            raise OccurrenceNotFound
                        if parsed_etag != row.version:
                            raise StaleOccurrence
                        if row.status == Occurrence.Status.CANCELLED:
                            raise OccurrenceStateConflict

                        target_location_id = values.get("location_id", row.location_id)
                        location_changed = target_location_id != row.location_id
                        if location_changed:
                            location = get_active_capacity_location(
                                workspace_id, target_location_id
                            )
                            if location is None:
                                raise OccurrenceValidation([("location_id", "invalid")])
                        else:
                            _, loc_map, _ = get_capacity_display_maps(
                                workspace_id,
                                service_ids=[],
                                location_ids=[target_location_id],
                                provider_ids=[],
                            )
                            location = loc_map.get(target_location_id)
                            if location is None:
                                raise OccurrenceValidation([("location_id", "invalid")])

                        target_provider_id = values.get("provider_id", row.provider_id)
                        if target_provider_id is not None and target_provider_id != row.provider_id:
                            provider = get_active_capacity_provider(
                                workspace_id, target_provider_id
                            )
                            if provider is None:
                                raise OccurrenceValidation([("provider_id", "invalid")])
                        elif target_provider_id is not None:
                            _, _, prov_map = get_capacity_display_maps(
                                workspace_id,
                                service_ids=[],
                                location_ids=[],
                                provider_ids=[target_provider_id],
                            )
                            provider = prov_map.get(target_provider_id)
                        else:
                            provider = None

                        timing_changed = "starts_at" in values or "ends_at" in values
                        next_starts_at = values.get("starts_at", row.starts_at)
                        next_ends_at = values.get("ends_at", row.ends_at)
                        if timing_changed:
                            now = timezone.now()
                            try:
                                validate_occurrence_window(
                                    next_starts_at,
                                    next_ends_at,
                                    now=now,
                                    require_future_start=True,
                                )
                            except ValueError as err:
                                raise OccurrenceValidation([(str(err), "invalid")]) from err

                        next_total_capacity = values.get("total_capacity", row.total_capacity)
                        if next_total_capacity < row.reserved_quantity:
                            from apps.booking.application.capacity_expiry import (
                                expire_due_holds_for_occurrence,
                            )

                            expire_due_holds_for_occurrence(row, now=timezone.now())
                        if next_total_capacity < row.reserved_quantity:
                            raise OccurrenceConflict

                        if location_changed:
                            explicit_branch_present = "branch_id" in values
                            explicit_branch_id = values.get("branch_id")
                            explicit_department_present = "department_id" in values
                            explicit_department_id = values.get("department_id")
                        else:
                            explicit_branch_present = True
                            explicit_branch_id = values.get("branch_id", row.branch_id)
                            explicit_department_present = True
                            explicit_department_id = values.get("department_id", row.department_id)

                        try:
                            next_branch_id, next_department_id = resolve_occurrence_scope(
                                location_branch_id=location.branch_id,
                                location_department_id=location.department_id,
                                explicit_branch_present=explicit_branch_present,
                                explicit_branch_id=explicit_branch_id,
                                explicit_department_present=explicit_department_present,
                                explicit_department_id=explicit_department_id,
                            )
                        except ValueError as err:
                            raise OccurrenceValidation([(str(err), "invalid")]) from err

                        scope_changed = (
                            next_branch_id != row.branch_id
                            or next_department_id != row.department_id
                        )
                        if (scope_changed or location_changed) and not validate_active_org_scope(
                            workspace_id, next_branch_id, next_department_id
                        ):
                            field = (
                                "department_id" if next_department_id is not None else "branch_id"
                            )
                            raise OccurrenceValidation([(field, "invalid")])

                        next_title = values["title"] if "title" in values else dict(row.title or {})
                        next_code = values.get("code", row.code)
                        next_is_public = values.get("is_public", row.is_public)
                        next_time_zone = location.time_zone if location_changed else row.time_zone

                        capacity_changed = next_total_capacity != row.total_capacity
                        non_capacity_changed = any(
                            (
                                location_changed,
                                target_provider_id != row.provider_id,
                                next_title != (row.title or {}),
                                next_code != row.code,
                                next_starts_at != row.starts_at,
                                next_ends_at != row.ends_at,
                                next_is_public != row.is_public,
                                next_branch_id != row.branch_id,
                                next_department_id != row.department_id,
                                next_time_zone != row.time_zone,
                            )
                        )

                        if not capacity_changed and not non_capacity_changed:
                            svc_map, _, _ = get_capacity_display_maps(
                                workspace_id,
                                service_ids=[row.service_id],
                                location_ids=[],
                                provider_ids=[],
                            )
                            return 200, _serialize_occurrence(
                                row,
                                service=svc_map.get(row.service_id),
                                location=location,
                                provider=provider,
                            ).body

                        previous_total_capacity = row.total_capacity
                        row.location_id = target_location_id
                        row.provider_id = target_provider_id
                        row.branch_id = next_branch_id
                        row.department_id = next_department_id
                        row.title = next_title
                        row.code = next_code
                        row.time_zone = next_time_zone
                        row.starts_at = next_starts_at
                        row.ends_at = next_ends_at
                        row.total_capacity = next_total_capacity
                        row.is_public = next_is_public
                        row.version += 1
                        row.updated_at = _monotonic_now(row.updated_at)

                        try:
                            with transaction.atomic():
                                row.save(
                                    update_fields=[
                                        "location_id",
                                        "provider_id",
                                        "branch_id",
                                        "department_id",
                                        "title",
                                        "code",
                                        "time_zone",
                                        "starts_at",
                                        "ends_at",
                                        "total_capacity",
                                        "is_public",
                                        "version",
                                        "updated_at",
                                    ]
                                )
                        except IntegrityError as error:
                            if _is_unique_code_violation(error):
                                raise OccurrenceConflict from error
                            raise

                        if capacity_changed:
                            _emit_event_and_audit(
                                row,
                                event_type=OCCURRENCE_CAPACITY_CHANGED,
                                actor_type=actor_type,
                                actor_id=actor_id,
                                request_id=request_id,
                                previous_total_capacity=previous_total_capacity,
                            )
                        if non_capacity_changed:
                            _emit_event_and_audit(
                                row,
                                event_type=OCCURRENCE_UPDATED,
                                actor_type=actor_type,
                                actor_id=actor_id,
                                request_id=request_id,
                            )

                        svc_map, _, _ = get_capacity_display_maps(
                            workspace_id,
                            service_ids=[row.service_id],
                            location_ids=[],
                            provider_ids=[],
                        )
                        return 200, _serialize_occurrence(
                            row,
                            service=svc_map.get(row.service_id),
                            location=location,
                            provider=provider,
                        ).body

                    if idempotency_key is not None:
                        scope = IdempotencyScope(
                            workspace_id=workspace_id,
                            caller_type=actor_type,
                            caller_id=actor_id,
                            operation="booking.occurrences.update",
                            method="PATCH",
                            route=f"/v1/occurrences/{occurrence_id}",
                        )
                        outcome = self.idempotency.run_atomic(
                            scope,
                            idempotency_key,
                            _fingerprint_patch(values, expected_etag),
                            _execute,
                        )
                        return (
                            OccurrenceSnapshot(
                                body=outcome.body,
                                etag=format_etag(outcome.body["version"]),
                            ),
                            outcome.replayed,
                        )

                    _, body = _execute()
                    return OccurrenceSnapshot(body=body, etag=format_etag(body["version"])), False
            except (OperationalError, InterfaceError) as error:
                raise Unavailable from error

    def transition(
        self,
        actor,
        workspace_id: UUID,
        occurrence_id: UUID,
        action: str,
        request_id: str | None,
        *,
        expected_etag: str | None = None,
        idempotency_key: str | None = None,
    ) -> tuple[OccurrenceSnapshot, bool]:
        with map_booking_dependencies():
            self._admit_write(actor, workspace_id)
            if action not in OCCURRENCE_ACTIONS:
                raise OccurrenceValidation([("action", "invalid")])
            if expected_etag is not None:
                try:
                    parsed = parse_etag(expected_etag)
                except ValueError as error:
                    raise OccurrenceValidation([("if_match", "invalid")]) from error
                if parsed == "*":
                    raise OccurrenceValidation([("if_match", "invalid")])

            try:
                with transaction.atomic():
                    actor_type, actor_id, _ = self._authorize_write(actor, workspace_id)

                    def _execute() -> tuple[int, dict]:
                        row = (
                            Occurrence.objects.select_for_update()
                            .filter(pk=occurrence_id, workspace_id=workspace_id)
                            .first()
                        )
                        if row is None:
                            raise OccurrenceNotFound
                        _check_expected_etag(expected_etag, row.version, required=False)

                        previous_status = row.status
                        try:
                            target_status = next_occurrence_status(previous_status, action)
                        except ValueError as error:
                            raise OccurrenceStateConflict from error

                        if action == "reopen":
                            if get_active_capacity_service(workspace_id, row.service_id) is None:
                                raise OccurrenceStateConflict
                            if get_active_capacity_location(workspace_id, row.location_id) is None:
                                raise OccurrenceStateConflict
                            if (
                                row.provider_id is not None
                                and get_active_capacity_provider(workspace_id, row.provider_id)
                                is None
                            ):
                                raise OccurrenceStateConflict
                            if not validate_active_org_scope(
                                workspace_id, row.branch_id, row.department_id
                            ):
                                raise OccurrenceStateConflict

                        if action == "cancel" and row.reserved_quantity > 0:
                            from apps.booking.application.capacity_expiry import (
                                expire_due_holds_for_occurrence,
                            )

                            expire_due_holds_for_occurrence(row, now=timezone.now())
                        if action == "cancel" and row.reserved_quantity > 0:
                            raise OccurrenceStateConflict

                        row.status = target_status
                        row.version += 1
                        row.updated_at = _monotonic_now(row.updated_at)
                        row.save(update_fields=["status", "version", "updated_at"])

                        _emit_event_and_audit(
                            row,
                            event_type=_ACTION_EVENT[action],
                            actor_type=actor_type,
                            actor_id=actor_id,
                            request_id=request_id,
                            previous_status=previous_status,
                        )
                        return 200, _snapshot_from_row(row).body

                    if idempotency_key is not None:
                        scope = IdempotencyScope(
                            workspace_id=workspace_id,
                            caller_type=actor_type,
                            caller_id=actor_id,
                            operation=f"booking.occurrences.{action}",
                            method="POST",
                            route=f"/v1/occurrences/{occurrence_id}/{action}",
                        )
                        payload = {"if_match": expected_etag} if expected_etag is not None else {}
                        outcome = self.idempotency.run_atomic(
                            scope, idempotency_key, payload, _execute
                        )
                        return (
                            OccurrenceSnapshot(
                                body=outcome.body,
                                etag=format_etag(outcome.body["version"]),
                            ),
                            outcome.replayed,
                        )

                    _, body = _execute()
                    return OccurrenceSnapshot(body=body, etag=format_etag(body["version"])), False
            except (OperationalError, InterfaceError) as error:
                raise Unavailable from error
