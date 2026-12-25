from datetime import UTC, timedelta

from django.db import DatabaseError, InterfaceError, OperationalError, transaction
from django.db.models import Q
from django.utils import timezone

from apps.catalog.application.ports import (
    LocationNotFound,
    LocationPage,
    LocationPreconditionRequired,
    LocationSnapshot,
    LocationValidation,
    RateLimited,
    StaleLocation,
    Unavailable,
)
from apps.catalog.domain.locations import validate_location_create, validate_location_patch
from apps.catalog.domain.profile import format_etag, parse_etag
from apps.catalog.models import Location
from apps.identity.application.ports import AuthenticationRequired, DependencyUnavailable
from apps.integrations.application.events import record_event
from apps.integrations.application.idempotency import (
    IdempotencyInProgress,
    IdempotencyKeyInvalid,
    IdempotencyKeyReused,
    IdempotencyScope,
    IdempotencyService,
)
from apps.workspaces.application.permissions import (
    lock_workspace,
    memberships_granting,
    owner_membership_for,
)
from apps.workspaces.domain.permissions import READ_LOCATIONS, WRITE_LOCATIONS
from modora.api.pagination import SignedCursorCodec

_CURSOR_CODEC = SignedCursorCodec("catalog.locations.cursor")


def _iso_utc(dt):
    return dt.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _database_failure(error):
    cause = error.__cause__
    return Unavailable(retry_after=1 if getattr(cause, "sqlstate", None) == "55P03" else None)


def location_body(location: Location) -> dict:
    return {
        "id": str(location.pk),
        "workspace_id": str(location.workspace_id),
        "name": dict(location.name or {}),
        "kind": location.kind,
        "time_zone": location.time_zone,
        "address": dict(location.address) if location.address is not None else None,
        "meeting_instructions": (
            dict(location.meeting_instructions)
            if location.meeting_instructions is not None
            else None
        ),
        "is_active": location.is_active,
        "is_public": location.is_public,
        "version": location.version,
        "created_at": _iso_utc(location.created_at),
        "updated_at": _iso_utc(location.updated_at),
    }


def location_snapshot(location: Location) -> LocationSnapshot:
    return LocationSnapshot(location_body(location), format_etag(location.version))


def _emit_location_event(location: Location, *, event_type: str, request_id, actor_type, actor_id):
    timestamp = _iso_utc(location.updated_at)
    record_event(
        workspace_id=location.workspace_id,
        event_type=event_type,
        version=1,
        occurred_at=location.updated_at,
        request_id=request_id,
        actor_type=actor_type,
        actor_id=actor_id,
        data={
            "object": "location",
            "id": str(location.pk),
            "kind": location.kind,
            "time_zone": location.time_zone,
            "is_active": location.is_active,
            "is_public": location.is_public,
            "updated_at": timestamp,
        },
    )


def _parse_expected_version(expected_etag):
    if expected_etag is None:
        raise LocationPreconditionRequired
    try:
        parsed = parse_etag(expected_etag)
    except ValueError as err:
        raise LocationValidation([("if_match", "invalid")]) from err
    if parsed == "*":
        raise LocationValidation([("if_match", "invalid")])
    return parsed


def _list_locations_page(
    workspace_id, *, limit: int, cursor: str | None, filters: dict
) -> LocationPage:
    qs = Location.objects.filter(workspace_id=workspace_id)
    if "kind" in filters:
        qs = qs.filter(kind=filters["kind"])
    if "is_active" in filters:
        qs = qs.filter(is_active=filters["is_active"])
    if "is_public" in filters:
        qs = qs.filter(is_public=filters["is_public"])

    direction = None
    if cursor is not None:
        try:
            direction, anchor_created_at, anchor_id = _CURSOR_CODEC.decode(cursor, workspace_id)
        except ValueError as err:
            raise LocationValidation([("cursor", "invalid")]) from err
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
        return LocationPage(results=(), next=None, previous=None)

    first = rows[0]
    last = rows[-1]

    if direction == "previous":
        has_next = True
        has_previous = has_more
    else:
        has_next = has_more
        has_previous = direction == "next"

    next_cursor = (
        _CURSOR_CODEC.encode(workspace_id, "next", last.created_at, last.pk) if has_next else None
    )
    prev_cursor = (
        _CURSOR_CODEC.encode(workspace_id, "previous", first.created_at, first.pk)
        if has_previous
        else None
    )
    return LocationPage(
        results=tuple(location_body(row) for row in rows),
        next=next_cursor,
        previous=prev_cursor,
    )


def _create_location_record(
    workspace_id, normalized: dict, request_id, *, actor_type, actor_id
) -> LocationSnapshot:
    now = timezone.now()
    location = Location.objects.create(
        workspace_id=workspace_id,
        name=normalized["name"],
        kind=normalized["kind"],
        time_zone=normalized["time_zone"],
        address=normalized.get("address"),
        meeting_instructions=normalized.get("meeting_instructions"),
        is_active=normalized.get("is_active", True),
        is_public=normalized.get("is_public", True),
        version=1,
        created_at=now,
        updated_at=now,
    )
    _emit_location_event(
        location,
        event_type="location.created",
        request_id=request_id,
        actor_type=actor_type,
        actor_id=actor_id,
    )
    return location_snapshot(location)


def _update_location_record(
    workspace_id,
    location_id,
    normalized: dict,
    expected_version: int,
    request_id,
    *,
    actor_type,
    actor_id,
) -> LocationSnapshot:
    location = (
        Location.objects.select_for_update()
        .filter(pk=location_id, workspace_id=workspace_id)
        .first()
    )
    if location is None:
        raise LocationNotFound
    if location.version != expected_version:
        raise StaleLocation

    changes = {
        field: value for field, value in normalized.items() if getattr(location, field) != value
    }
    if changes:
        for field, value in changes.items():
            setattr(location, field, value)
        location.version += 1
        location.updated_at = max(timezone.now(), location.updated_at + timedelta(microseconds=1))
        location.save(update_fields=[*changes, "version", "updated_at"])
        _emit_location_event(
            location,
            event_type="location.updated",
            request_id=request_id,
            actor_type=actor_type,
            actor_id=actor_id,
        )
    return location_snapshot(location)


class LocationService:
    def __init__(self, current_account_id, locked_account_id, admission, locks):
        self.current_account_id = current_account_id
        self.locked_account_id = locked_account_id
        self.admission = admission
        self.locks = locks

    def list(
        self, token, workspace_id, source="local", *, limit=25, cursor=None, filters=None
    ) -> LocationPage:
        try:
            account_id = self.current_account_id(token)
            if not memberships_granting(account_id, workspace_id, READ_LOCATIONS).exists():
                raise LocationNotFound
            admission = self.admission.admit("read", account_id, workspace_id, source)
            if not admission.allowed:
                raise RateLimited(admission.retry_after)
            return _list_locations_page(
                workspace_id, limit=limit, cursor=cursor, filters=filters or {}
            )
        except (LocationNotFound, LocationValidation, RateLimited):
            raise
        except DatabaseError as error:
            raise _database_failure(error) from error
        except DependencyUnavailable as error:
            raise Unavailable from error

    def list_by_credential(
        self, workspace_id, *, limit=25, cursor=None, filters=None
    ) -> LocationPage:
        try:
            return _list_locations_page(
                workspace_id, limit=limit, cursor=cursor, filters=filters or {}
            )
        except LocationValidation:
            raise
        except DatabaseError as error:
            raise _database_failure(error) from error

    def read(self, token, workspace_id, location_id, source="local") -> LocationSnapshot:
        try:
            account_id = self.current_account_id(token)
            if not memberships_granting(account_id, workspace_id, READ_LOCATIONS).exists():
                raise LocationNotFound
            admission = self.admission.admit("read", account_id, workspace_id, source)
            if not admission.allowed:
                raise RateLimited(admission.retry_after)
            location = Location.objects.filter(pk=location_id, workspace_id=workspace_id).first()
            if location is None:
                raise LocationNotFound
            return location_snapshot(location)
        except (LocationNotFound, RateLimited):
            raise
        except DatabaseError as error:
            raise _database_failure(error) from error
        except DependencyUnavailable as error:
            raise Unavailable from error

    def read_by_credential(self, workspace_id, location_id) -> LocationSnapshot:
        try:
            location = Location.objects.filter(pk=location_id, workspace_id=workspace_id).first()
            if location is None:
                raise LocationNotFound
            return location_snapshot(location)
        except LocationNotFound:
            raise
        except DatabaseError as error:
            raise _database_failure(error) from error

    def create(
        self,
        token,
        workspace_id,
        values,
        source,
        request_id,
        *,
        idempotency_key=None,
    ) -> tuple[LocationSnapshot, bool]:
        try:
            account_id = self.current_account_id(token)
            member_id = owner_membership_for(account_id, workspace_id, WRITE_LOCATIONS)
            if member_id is None:
                raise LocationNotFound
            normalized, errors = validate_location_create(values)
            if errors:
                raise LocationValidation(errors)
            admission = self.admission.admit("write", account_id, workspace_id, source)
            if not admission.allowed:
                raise RateLimited(admission.retry_after)

            def _apply():
                self.locks.set_timeout()
                if self.locked_account_id(token) != account_id:
                    raise AuthenticationRequired
                locked_member_id = owner_membership_for(
                    account_id, workspace_id, WRITE_LOCATIONS, lock=True
                )
                if locked_member_id is None:
                    raise LocationNotFound
                return _create_location_record(
                    workspace_id,
                    normalized,
                    request_id,
                    actor_type="member",
                    actor_id=locked_member_id,
                )

            if idempotency_key is None:
                with transaction.atomic(durable=True):
                    return _apply(), False

            scope = IdempotencyScope(
                workspace_id=workspace_id,
                caller_type="member",
                caller_id=member_id,
                operation="catalog.locations.create",
                method="POST",
                route="/v1/locations",
            )
            outcome = IdempotencyService().run_atomic(
                scope,
                idempotency_key,
                {"values": normalized},
                lambda: (201, {"body": (snap := _apply()).body, "etag": snap.etag}),
            )
            return LocationSnapshot(outcome.body["body"], outcome.body["etag"]), outcome.replayed
        except (
            AuthenticationRequired,
            LocationNotFound,
            LocationValidation,
            RateLimited,
            IdempotencyKeyInvalid,
            IdempotencyKeyReused,
            IdempotencyInProgress,
        ):
            raise
        except (OperationalError, InterfaceError) as error:
            raise _database_failure(error) from error
        except DependencyUnavailable as error:
            if isinstance(error.__cause__, DatabaseError):
                raise _database_failure(error.__cause__) from error
            raise Unavailable from error

    def create_by_credential(
        self,
        credential_id,
        workspace_id,
        values,
        request_id,
        *,
        idempotency_key=None,
    ) -> tuple[LocationSnapshot, bool]:
        try:
            normalized, errors = validate_location_create(values)
            if errors:
                raise LocationValidation(errors)

            def _apply():
                self.locks.set_timeout()
                if not lock_workspace(workspace_id):
                    raise LocationNotFound
                return _create_location_record(
                    workspace_id,
                    normalized,
                    request_id,
                    actor_type="api_credential",
                    actor_id=credential_id,
                )

            if idempotency_key is None:
                with transaction.atomic(durable=True):
                    return _apply(), False

            scope = IdempotencyScope(
                workspace_id=workspace_id,
                caller_type="api_credential",
                caller_id=credential_id,
                operation="catalog.locations.create",
                method="POST",
                route="/v1/locations",
            )
            outcome = IdempotencyService().run_atomic(
                scope,
                idempotency_key,
                {"values": normalized},
                lambda: (201, {"body": (snap := _apply()).body, "etag": snap.etag}),
            )
            return LocationSnapshot(outcome.body["body"], outcome.body["etag"]), outcome.replayed
        except (
            LocationNotFound,
            LocationValidation,
            IdempotencyKeyInvalid,
            IdempotencyKeyReused,
            IdempotencyInProgress,
        ):
            raise
        except (OperationalError, InterfaceError) as error:
            raise _database_failure(error) from error

    def update(
        self,
        token,
        workspace_id,
        location_id,
        values,
        expected_etag,
        source,
        request_id,
        *,
        idempotency_key=None,
    ) -> tuple[LocationSnapshot, bool]:
        try:
            account_id = self.current_account_id(token)
            member_id = owner_membership_for(account_id, workspace_id, WRITE_LOCATIONS)
            if member_id is None:
                raise LocationNotFound
            expected_version = _parse_expected_version(expected_etag)
            normalized, errors = validate_location_patch(values)
            if errors:
                raise LocationValidation(errors)
            admission = self.admission.admit("write", account_id, workspace_id, source)
            if not admission.allowed:
                raise RateLimited(admission.retry_after)

            def _apply():
                self.locks.set_timeout()
                if self.locked_account_id(token) != account_id:
                    raise AuthenticationRequired
                locked_member_id = owner_membership_for(
                    account_id, workspace_id, WRITE_LOCATIONS, lock=True
                )
                if locked_member_id is None:
                    raise LocationNotFound
                return _update_location_record(
                    workspace_id,
                    location_id,
                    normalized,
                    expected_version,
                    request_id,
                    actor_type="member",
                    actor_id=locked_member_id,
                )

            if idempotency_key is None:
                with transaction.atomic(durable=True):
                    return _apply(), False

            scope = IdempotencyScope(
                workspace_id=workspace_id,
                caller_type="member",
                caller_id=member_id,
                operation="catalog.locations.update",
                method="PATCH",
                route=f"/v1/locations/{location_id}",
            )
            outcome = IdempotencyService().run_atomic(
                scope,
                idempotency_key,
                {"values": normalized, "if_match": expected_etag},
                lambda: (200, {"body": (snap := _apply()).body, "etag": snap.etag}),
            )
            return LocationSnapshot(outcome.body["body"], outcome.body["etag"]), outcome.replayed
        except (
            AuthenticationRequired,
            LocationNotFound,
            LocationValidation,
            StaleLocation,
            LocationPreconditionRequired,
            RateLimited,
            IdempotencyKeyInvalid,
            IdempotencyKeyReused,
            IdempotencyInProgress,
        ):
            raise
        except (OperationalError, InterfaceError) as error:
            raise _database_failure(error) from error
        except DependencyUnavailable as error:
            if isinstance(error.__cause__, DatabaseError):
                raise _database_failure(error.__cause__) from error
            raise Unavailable from error

    def update_by_credential(
        self,
        credential_id,
        workspace_id,
        location_id,
        values,
        expected_etag,
        request_id,
        *,
        idempotency_key=None,
    ) -> tuple[LocationSnapshot, bool]:
        try:
            expected_version = _parse_expected_version(expected_etag)
            normalized, errors = validate_location_patch(values)
            if errors:
                raise LocationValidation(errors)

            def _apply():
                self.locks.set_timeout()
                if not lock_workspace(workspace_id):
                    raise LocationNotFound
                return _update_location_record(
                    workspace_id,
                    location_id,
                    normalized,
                    expected_version,
                    request_id,
                    actor_type="api_credential",
                    actor_id=credential_id,
                )

            if idempotency_key is None:
                with transaction.atomic(durable=True):
                    return _apply(), False

            scope = IdempotencyScope(
                workspace_id=workspace_id,
                caller_type="api_credential",
                caller_id=credential_id,
                operation="catalog.locations.update",
                method="PATCH",
                route=f"/v1/locations/{location_id}",
            )
            outcome = IdempotencyService().run_atomic(
                scope,
                idempotency_key,
                {"values": normalized, "if_match": expected_etag},
                lambda: (200, {"body": (snap := _apply()).body, "etag": snap.etag}),
            )
            return LocationSnapshot(outcome.body["body"], outcome.body["etag"]), outcome.replayed
        except (
            LocationNotFound,
            LocationValidation,
            StaleLocation,
            LocationPreconditionRequired,
            IdempotencyKeyInvalid,
            IdempotencyKeyReused,
            IdempotencyInProgress,
        ):
            raise
        except (OperationalError, InterfaceError) as error:
            raise _database_failure(error) from error
