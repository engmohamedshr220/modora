"""Application use cases and selectors for BookableResource (P7.01)."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, timedelta
from uuid import UUID

from django.db import DatabaseError, IntegrityError, InterfaceError, OperationalError, transaction
from django.db.models import Q
from django.utils import timezone

from apps.catalog.application.ports import (
    BookableResourceInfo,
    RateLimited,
    ResourceConflict,
    ResourceEntitlementRequired,
    ResourceNotFound,
    ResourcePage,
    ResourcePreconditionRequired,
    ResourceSnapshot,
    ResourceStateConflict,
    ResourceValidation,
    StaleResource,
    Unavailable,
)
from apps.catalog.domain.profile import format_etag, parse_etag
from apps.catalog.domain.resources import (
    next_resource_status,
    resolve_resource_scope,
    validate_resource_create,
    validate_resource_patch,
)
from apps.catalog.models import BookableResource, Location
from apps.identity.application.ports import AuthenticationRequired, DependencyUnavailable
from apps.integrations.application.credential_auth import require_active_credential
from apps.integrations.application.credential_types import (
    CredentialAuthenticationRequired,
    CredentialPermissionDenied,
)
from apps.integrations.application.events import record_resource_event
from apps.integrations.application.idempotency import (
    IdempotencyInProgress,
    IdempotencyKeyInvalid,
    IdempotencyKeyReused,
    IdempotencyScope,
    IdempotencyService,
)
from apps.workspaces.application.audit import record_resource_audit
from apps.workspaces.application.entitlements import require_module_access
from apps.workspaces.application.permissions import (
    WORKSPACE_WIDE_SCOPE,
    lock_workspace,
    owner_membership_for,
    resolve_membership_scope,
    scope_allows_target,
    scope_location_filter,
    validate_active_org_scope,
)
from apps.workspaces.application.ports import EntitlementRequired
from apps.workspaces.domain.entitlements import RESOURCE_MANAGEMENT
from apps.workspaces.domain.permissions import READ_RESOURCES, WRITE_RESOURCES
from modora.api.pagination import SignedCursorCodec

_CURSOR_CODEC = SignedCursorCodec("catalog.resources.cursor")
_ACTION_EVENT_TYPE = {
    "activate": "resource.activated",
    "deactivate": "resource.deactivated",
    "archive": "resource.archived",
}


def _iso_utc(dt) -> str:
    return dt.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _database_failure(error) -> Unavailable:
    cause = error.__cause__
    return Unavailable(retry_after=1 if getattr(cause, "sqlstate", None) == "55P03" else None)


def _is_unique_code_violation(error: IntegrityError) -> bool:
    cause = error.__cause__
    constraint = getattr(getattr(cause, "diag", None), "constraint_name", None)
    if constraint == "catalog_resource_unique_loc_code":
        return True
    return "catalog_resource_unique_loc_code" in str(error)


def _require_resource_entitlement(workspace_id) -> None:
    try:
        require_module_access(workspace_id, RESOURCE_MANAGEMENT)
    except EntitlementRequired as err:
        raise ResourceEntitlementRequired from err


def resource_body(resource: BookableResource) -> dict:
    return {
        "id": str(resource.pk),
        "workspace_id": str(resource.workspace_id),
        "location_id": str(resource.location_id),
        "name": dict(resource.name or {}),
        "code": resource.code,
        "resource_type": resource.resource_type,
        "description": dict(resource.description or {}),
        "status": resource.status,
        "branch_id": str(resource.branch_id) if resource.branch_id else None,
        "department_id": str(resource.department_id) if resource.department_id else None,
        "version": resource.version,
        "created_at": _iso_utc(resource.created_at),
        "updated_at": _iso_utc(resource.updated_at),
    }


def resource_snapshot(resource: BookableResource) -> ResourceSnapshot:
    return ResourceSnapshot(resource_body(resource), format_etag(resource.version))


def _record_resource_mutation_observability(
    resource: BookableResource,
    *,
    action: str,
    request_id,
    actor_type: str,
    actor_id,
    previous_status: str | None = None,
) -> None:
    record_resource_event(
        workspace_id=resource.workspace_id,
        event_type=action,
        resource_id=resource.pk,
        location_id=resource.location_id,
        resource_type=resource.resource_type,
        code=resource.code,
        status=resource.status,
        branch_id=resource.branch_id,
        department_id=resource.department_id,
        updated_at=resource.updated_at,
        request_id=request_id,
        actor_type=actor_type,
        actor_id=actor_id,
        previous_status=previous_status,
    )
    metadata = {
        "resource_id": str(resource.pk),
        "location_id": str(resource.location_id),
        "resource_type": resource.resource_type,
        "code": resource.code,
        "status": resource.status,
        "branch_id": str(resource.branch_id) if resource.branch_id else None,
        "department_id": str(resource.department_id) if resource.department_id else None,
        "actor_type": actor_type,
    }
    if previous_status is not None:
        metadata["previous_status"] = previous_status
    record_resource_audit(
        resource.workspace_id,
        actor_id,
        action=action,
        occurred_at=resource.updated_at,
        metadata=metadata,
        request_id=request_id,
    )


def _parse_expected_version(expected_etag, *, required: bool) -> int | None:
    if expected_etag is None:
        if required:
            raise ResourcePreconditionRequired
        return None
    try:
        parsed = parse_etag(expected_etag)
    except ValueError as err:
        raise ResourceValidation([("if_match", "invalid")]) from err
    if parsed == "*":
        raise ResourceValidation([("if_match", "invalid")])
    return parsed


def _normalize_for_fingerprint(normalized: dict) -> dict:
    payload: dict = {}
    for key, value in normalized.items():
        if isinstance(value, UUID):
            payload[key] = str(value)
        elif isinstance(value, dict):
            payload[key] = dict(value)
        else:
            payload[key] = value
    return payload


def _list_resources_page(
    workspace_id,
    *,
    limit: int,
    cursor: str | None,
    filters: dict,
    scope=WORKSPACE_WIDE_SCOPE,
) -> ResourcePage:
    qs = BookableResource.objects.filter(scope_location_filter(scope), workspace_id=workspace_id)
    if "location_id" in filters:
        qs = qs.filter(location_id=filters["location_id"])
    if "resource_type" in filters:
        qs = qs.filter(resource_type=filters["resource_type"])
    if "status" in filters:
        qs = qs.filter(status=filters["status"])
    if "branch_id" in filters:
        qs = qs.filter(branch_id=filters["branch_id"])
    if "department_id" in filters:
        qs = qs.filter(department_id=filters["department_id"])

    direction = None
    if cursor is not None:
        try:
            direction, anchor_created_at, anchor_id = _CURSOR_CODEC.decode(cursor, workspace_id)
        except ValueError as err:
            raise ResourceValidation([("cursor", "invalid")]) from err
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
        return ResourcePage((), None, None)

    first, last = rows[0], rows[-1]
    if direction is None:
        prev_cursor = None
        next_cursor = (
            _CURSOR_CODEC.encode(workspace_id, "next", last.created_at, last.pk)
            if has_more
            else None
        )
    elif direction == "next":
        prev_cursor = _CURSOR_CODEC.encode(workspace_id, "previous", first.created_at, first.pk)
        next_cursor = (
            _CURSOR_CODEC.encode(workspace_id, "next", last.created_at, last.pk)
            if has_more
            else None
        )
    else:
        prev_cursor = (
            _CURSOR_CODEC.encode(workspace_id, "previous", first.created_at, first.pk)
            if has_more
            else None
        )
        next_cursor = _CURSOR_CODEC.encode(workspace_id, "next", last.created_at, last.pk)

    return ResourcePage(tuple(resource_body(row) for row in rows), next_cursor, prev_cursor)


def _create_resource_record(
    workspace_id,
    normalized: dict,
    request_id,
    *,
    actor_type: str,
    actor_id,
) -> ResourceSnapshot:
    location = Location.objects.filter(
        pk=normalized["location_id"],
        workspace_id=workspace_id,
        is_active=True,
    ).first()
    if location is None:
        raise ResourceValidation([("location_id", "invalid")])

    try:
        branch_id, department_id = resolve_resource_scope(
            location_branch_id=location.branch_id,
            location_department_id=location.department_id,
            explicit_branch_present="branch_id" in normalized,
            explicit_branch_id=normalized.get("branch_id"),
            explicit_department_present="department_id" in normalized,
            explicit_department_id=normalized.get("department_id"),
        )
    except ValueError as err:
        raise ResourceValidation([(str(err), "invalid")]) from err

    if not validate_active_org_scope(workspace_id, branch_id, department_id):
        field = "department_id" if department_id is not None else "branch_id"
        raise ResourceValidation([(field, "invalid")])

    now = timezone.now()
    try:
        resource = BookableResource.objects.create(
            workspace_id=workspace_id,
            location=location,
            name=normalized["name"],
            code=normalized["code"],
            resource_type=normalized["resource_type"],
            description=normalized.get("description", {}),
            status="active",
            branch_id=branch_id,
            department_id=department_id,
            version=1,
            created_at=now,
            updated_at=now,
        )
    except IntegrityError as err:
        if _is_unique_code_violation(err):
            raise ResourceConflict from err
        raise

    _record_resource_mutation_observability(
        resource,
        action="resource.created",
        request_id=request_id,
        actor_type=actor_type,
        actor_id=actor_id,
    )
    return resource_snapshot(resource)


def _update_resource_record(
    workspace_id,
    resource_id,
    normalized: dict,
    expected_version: int,
    request_id,
    *,
    actor_type: str,
    actor_id,
) -> ResourceSnapshot:
    resource = (
        BookableResource.objects.select_for_update()
        .select_related("location")
        .filter(pk=resource_id, workspace_id=workspace_id)
        .first()
    )
    if resource is None:
        raise ResourceNotFound
    if resource.version != expected_version:
        raise StaleResource
    if resource.status == "archived":
        raise ResourceStateConflict

    location_moved = (
        "location_id" in normalized and normalized["location_id"] != resource.location_id
    )
    if location_moved:
        location = Location.objects.filter(
            pk=normalized["location_id"],
            workspace_id=workspace_id,
            is_active=True,
        ).first()
        if location is None:
            raise ResourceValidation([("location_id", "invalid")])
    else:
        location = resource.location

    scope_touched = location_moved or "branch_id" in normalized or "department_id" in normalized
    if scope_touched:
        if location_moved:
            explicit_branch_present = "branch_id" in normalized
            explicit_branch_id = normalized.get("branch_id")
            explicit_dept_present = "department_id" in normalized
            explicit_dept_id = normalized.get("department_id")
        else:
            explicit_branch_present = True
            explicit_branch_id = normalized.get("branch_id", resource.branch_id)
            explicit_dept_present = True
            explicit_dept_id = normalized.get("department_id", resource.department_id)

        try:
            next_branch, next_dept = resolve_resource_scope(
                location_branch_id=location.branch_id,
                location_department_id=location.department_id,
                explicit_branch_present=explicit_branch_present,
                explicit_branch_id=explicit_branch_id,
                explicit_department_present=explicit_dept_present,
                explicit_department_id=explicit_dept_id,
            )
        except ValueError as err:
            raise ResourceValidation([(str(err), "invalid")]) from err

        if not validate_active_org_scope(workspace_id, next_branch, next_dept):
            field = "department_id" if next_dept is not None else "branch_id"
            raise ResourceValidation([(field, "invalid")])
    else:
        next_branch = resource.branch_id
        next_dept = resource.department_id

    candidate_updates: dict = {}
    for field in ("name", "code", "resource_type", "description"):
        if field in normalized and getattr(resource, field) != normalized[field]:
            candidate_updates[field] = normalized[field]
    if location_moved:
        candidate_updates["location_id"] = location.pk
    if next_branch != resource.branch_id:
        candidate_updates["branch_id"] = next_branch
    if next_dept != resource.department_id:
        candidate_updates["department_id"] = next_dept

    if candidate_updates:
        for field, value in candidate_updates.items():
            setattr(resource, field, value)
        resource.version += 1
        resource.updated_at = max(timezone.now(), resource.updated_at + timedelta(microseconds=1))
        try:
            resource.save(update_fields=[*candidate_updates, "version", "updated_at"])
        except IntegrityError as err:
            if _is_unique_code_violation(err):
                raise ResourceConflict from err
            raise
        _record_resource_mutation_observability(
            resource,
            action="resource.updated",
            request_id=request_id,
            actor_type=actor_type,
            actor_id=actor_id,
        )
    return resource_snapshot(resource)


def _transition_resource_record(
    workspace_id,
    resource_id,
    action: str,
    expected_version: int | None,
    request_id,
    *,
    actor_type: str,
    actor_id,
) -> ResourceSnapshot:
    resource = (
        BookableResource.objects.select_for_update()
        .select_related("location")
        .filter(pk=resource_id, workspace_id=workspace_id)
        .first()
    )
    if resource is None:
        raise ResourceNotFound
    if expected_version is not None and resource.version != expected_version:
        raise StaleResource

    previous_status = resource.status
    try:
        target_status = next_resource_status(previous_status, action)
    except ValueError as err:
        raise ResourceStateConflict from err

    if action == "activate":
        if not resource.location.is_active:
            raise ResourceStateConflict
        if not validate_active_org_scope(workspace_id, resource.branch_id, resource.department_id):
            raise ResourceStateConflict

    resource.status = target_status
    resource.version += 1
    resource.updated_at = max(timezone.now(), resource.updated_at + timedelta(microseconds=1))
    resource.save(update_fields=["status", "version", "updated_at"])
    _record_resource_mutation_observability(
        resource,
        action=_ACTION_EVENT_TYPE[action],
        request_id=request_id,
        actor_type=actor_type,
        actor_id=actor_id,
        previous_status=previous_status,
    )
    return resource_snapshot(resource)


def authorized_active_resource_ids(workspace_id, location_id, scope):
    """Return a scoped subquery for currently active resources at a location."""
    return BookableResource.objects.filter(
        scope_location_filter(scope),
        workspace_id=workspace_id,
        location_id=location_id,
        status="active",
    ).values_list("id", flat=True)


def list_active_resources_for_location(
    workspace_id: UUID,
    location_id: UUID,
    *,
    resource_id: UUID | None = None,
    scope=WORKSPACE_WIDE_SCOPE,
    limit: int = 100,
) -> list[BookableResourceInfo]:
    """Return at most limit + 1 scoped snapshots; the extra row signals overflow."""
    if not 1 <= limit <= 100:
        raise ValueError("limit")
    rows = BookableResource.objects.filter(
        scope_location_filter(scope),
        workspace_id=workspace_id,
        location_id=location_id,
        status="active",
    )
    if resource_id is not None:
        rows = rows.filter(pk=resource_id)
    return [
        BookableResourceInfo(
            id=row.pk,
            workspace_id=row.workspace_id,
            location_id=row.location_id,
            resource_type=row.resource_type,
            code=row.code,
            name=dict(row.name or {}),
            status=row.status,
            branch_id=row.branch_id,
            department_id=row.department_id,
        )
        for row in rows.order_by("code", "id")[: limit + 1]
    ]


def get_active_resources_for_booking(
    workspace_id: UUID,
    location_id: UUID,
    resource_ids: Sequence[UUID],
) -> tuple[BookableResourceInfo, ...]:
    """Return active BookableResourceInfo DTOs for P7.02 without exposing ORM models."""
    if not resource_ids:
        return ()
    rows = BookableResource.objects.filter(
        workspace_id=workspace_id,
        location_id=location_id,
        id__in=resource_ids,
        status="active",
    ).order_by("id")
    return tuple(
        BookableResourceInfo(
            id=row.pk,
            workspace_id=row.workspace_id,
            location_id=row.location_id,
            resource_type=row.resource_type,
            code=row.code,
            name=dict(row.name or {}),
            status=row.status,
            branch_id=row.branch_id,
            department_id=row.department_id,
        )
        for row in rows
    )


def get_resources_by_ids(
    workspace_id: UUID,
    resource_ids: Sequence[UUID],
) -> dict[UUID, BookableResourceInfo]:
    """Return workspace-scoped BookableResourceInfo DTOs (any status) in one batched query."""
    if not resource_ids:
        return {}
    rows = BookableResource.objects.filter(
        workspace_id=workspace_id,
        id__in=resource_ids,
    )
    return {
        row.pk: BookableResourceInfo(
            id=row.pk,
            workspace_id=row.workspace_id,
            location_id=row.location_id,
            resource_type=row.resource_type,
            code=row.code,
            name=dict(row.name or {}),
            status=row.status,
            branch_id=row.branch_id,
            department_id=row.department_id,
        )
        for row in rows
    }


def resource_status_in_workspace(workspace_id: UUID, resource_id: UUID) -> str | None:
    """Return resource status ('active'/'inactive'/'archived') or None if absent."""
    return (
        BookableResource.objects.filter(pk=resource_id, workspace_id=workspace_id)
        .values_list("status", flat=True)
        .first()
    )


class ResourceService:
    def __init__(self, current_account_id, locked_account_id, admission, locks):
        self.current_account_id = current_account_id
        self.locked_account_id = locked_account_id
        self.admission = admission
        self.locks = locks

    def list(
        self, token, workspace_id, source="local", *, limit=25, cursor=None, filters=None
    ) -> ResourcePage:
        try:
            account_id = self.current_account_id(token)
            scope = resolve_membership_scope(account_id, workspace_id, READ_RESOURCES)
            if scope is None:
                raise ResourceNotFound
            admission = self.admission.admit("read", account_id, workspace_id, source)
            if not admission.allowed:
                raise RateLimited(admission.retry_after)
            _require_resource_entitlement(workspace_id)
            return _list_resources_page(
                workspace_id,
                limit=limit,
                cursor=cursor,
                filters=filters or {},
                scope=scope,
            )
        except (
            AuthenticationRequired,
            ResourceNotFound,
            ResourceValidation,
            ResourceEntitlementRequired,
            RateLimited,
        ):
            raise
        except DatabaseError as error:
            raise _database_failure(error) from error
        except DependencyUnavailable as error:
            raise Unavailable from error

    def list_by_credential(
        self, workspace_id, *, limit=25, cursor=None, filters=None
    ) -> ResourcePage:
        try:
            _require_resource_entitlement(workspace_id)
            return _list_resources_page(
                workspace_id, limit=limit, cursor=cursor, filters=filters or {}
            )
        except (ResourceValidation, ResourceEntitlementRequired):
            raise
        except DatabaseError as error:
            raise _database_failure(error) from error

    def read(self, token, workspace_id, resource_id, source="local") -> ResourceSnapshot:
        try:
            account_id = self.current_account_id(token)
            scope = resolve_membership_scope(account_id, workspace_id, READ_RESOURCES)
            if scope is None:
                raise ResourceNotFound
            admission = self.admission.admit("read", account_id, workspace_id, source)
            if not admission.allowed:
                raise RateLimited(admission.retry_after)
            _require_resource_entitlement(workspace_id)
            resource = BookableResource.objects.filter(
                pk=resource_id, workspace_id=workspace_id
            ).first()
            if resource is None or not scope_allows_target(
                scope, branch_id=resource.branch_id, department_id=resource.department_id
            ):
                raise ResourceNotFound
            return resource_snapshot(resource)
        except (
            AuthenticationRequired,
            ResourceNotFound,
            ResourceEntitlementRequired,
            RateLimited,
        ):
            raise
        except DatabaseError as error:
            raise _database_failure(error) from error
        except DependencyUnavailable as error:
            raise Unavailable from error

    def read_by_credential(self, workspace_id, resource_id) -> ResourceSnapshot:
        try:
            _require_resource_entitlement(workspace_id)
            resource = BookableResource.objects.filter(
                pk=resource_id, workspace_id=workspace_id
            ).first()
            if resource is None:
                raise ResourceNotFound
            return resource_snapshot(resource)
        except (ResourceNotFound, ResourceEntitlementRequired):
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
    ) -> tuple[ResourceSnapshot, bool]:
        try:
            account_id = self.current_account_id(token)
            membership = owner_membership_for(account_id, workspace_id, WRITE_RESOURCES)
            if membership is None:
                raise ResourceNotFound
            admission = self.admission.admit("write", account_id, workspace_id, source)
            if not admission.allowed:
                raise RateLimited(admission.retry_after)
            _require_resource_entitlement(workspace_id)
            normalized, errors = validate_resource_create(values)
            if errors:
                raise ResourceValidation(errors)

            def _apply():
                self.locks.set_timeout()
                locked_acct = self.locked_account_id(token)
                locked_member = owner_membership_for(
                    locked_acct, workspace_id, WRITE_RESOURCES, lock=True
                )
                if locked_member is None:
                    raise ResourceNotFound
                _require_resource_entitlement(workspace_id)
                return _create_resource_record(
                    workspace_id,
                    normalized,
                    request_id,
                    actor_type="member",
                    actor_id=locked_member,
                )

            if idempotency_key is None:
                with transaction.atomic(durable=True):
                    return _apply(), False

            scope = IdempotencyScope(
                workspace_id=workspace_id,
                caller_type="member",
                caller_id=membership,
                operation="catalog.resources.create",
                method="POST",
                route="/v1/resources",
            )
            outcome = IdempotencyService().run_atomic(
                scope,
                idempotency_key,
                {"values": _normalize_for_fingerprint(normalized)},
                lambda: (201, {"body": (snap := _apply()).body, "etag": snap.etag}),
            )
            return ResourceSnapshot(outcome.body["body"], outcome.body["etag"]), outcome.replayed
        except (
            AuthenticationRequired,
            ResourceNotFound,
            ResourceValidation,
            ResourceConflict,
            ResourceEntitlementRequired,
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
    ) -> tuple[ResourceSnapshot, bool]:
        try:
            _require_resource_entitlement(workspace_id)
            normalized, errors = validate_resource_create(values)
            if errors:
                raise ResourceValidation(errors)

            def _apply():
                self.locks.set_timeout()
                if not lock_workspace(workspace_id):
                    raise ResourceNotFound
                require_active_credential(credential_id, workspace_id, "catalog:write", lock=True)
                _require_resource_entitlement(workspace_id)
                return _create_resource_record(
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
                operation="catalog.resources.create",
                method="POST",
                route="/v1/resources",
            )
            outcome = IdempotencyService().run_atomic(
                scope,
                idempotency_key,
                {"values": _normalize_for_fingerprint(normalized)},
                lambda: (201, {"body": (snap := _apply()).body, "etag": snap.etag}),
            )
            return ResourceSnapshot(outcome.body["body"], outcome.body["etag"]), outcome.replayed
        except (
            CredentialAuthenticationRequired,
            CredentialPermissionDenied,
            ResourceNotFound,
            ResourceValidation,
            ResourceConflict,
            ResourceEntitlementRequired,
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
        resource_id,
        values,
        expected_etag,
        source,
        request_id,
        *,
        idempotency_key=None,
    ) -> tuple[ResourceSnapshot, bool]:
        try:
            account_id = self.current_account_id(token)
            membership = owner_membership_for(account_id, workspace_id, WRITE_RESOURCES)
            if membership is None:
                raise ResourceNotFound
            admission = self.admission.admit("write", account_id, workspace_id, source)
            if not admission.allowed:
                raise RateLimited(admission.retry_after)
            _require_resource_entitlement(workspace_id)
            expected_version = _parse_expected_version(expected_etag, required=True)
            normalized, errors = validate_resource_patch(values)
            if errors:
                raise ResourceValidation(errors)

            def _apply():
                self.locks.set_timeout()
                locked_acct = self.locked_account_id(token)
                locked_member = owner_membership_for(
                    locked_acct, workspace_id, WRITE_RESOURCES, lock=True
                )
                if locked_member is None:
                    raise ResourceNotFound
                _require_resource_entitlement(workspace_id)
                return _update_resource_record(
                    workspace_id,
                    resource_id,
                    normalized,
                    expected_version,
                    request_id,
                    actor_type="member",
                    actor_id=locked_member,
                )

            if idempotency_key is None:
                with transaction.atomic(durable=True):
                    return _apply(), False

            scope = IdempotencyScope(
                workspace_id=workspace_id,
                caller_type="member",
                caller_id=membership,
                operation="catalog.resources.update",
                method="PATCH",
                route=f"/v1/resources/{resource_id}",
            )
            outcome = IdempotencyService().run_atomic(
                scope,
                idempotency_key,
                {
                    "values": _normalize_for_fingerprint(normalized),
                    "if_match": expected_etag,
                },
                lambda: (200, {"body": (snap := _apply()).body, "etag": snap.etag}),
            )
            return ResourceSnapshot(outcome.body["body"], outcome.body["etag"]), outcome.replayed
        except (
            AuthenticationRequired,
            ResourceNotFound,
            ResourceValidation,
            ResourceConflict,
            ResourceStateConflict,
            ResourcePreconditionRequired,
            StaleResource,
            ResourceEntitlementRequired,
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
        resource_id,
        values,
        expected_etag,
        request_id,
        *,
        idempotency_key=None,
    ) -> tuple[ResourceSnapshot, bool]:
        try:
            _require_resource_entitlement(workspace_id)
            expected_version = _parse_expected_version(expected_etag, required=True)
            normalized, errors = validate_resource_patch(values)
            if errors:
                raise ResourceValidation(errors)

            def _apply():
                self.locks.set_timeout()
                if not lock_workspace(workspace_id):
                    raise ResourceNotFound
                require_active_credential(credential_id, workspace_id, "catalog:write", lock=True)
                _require_resource_entitlement(workspace_id)
                return _update_resource_record(
                    workspace_id,
                    resource_id,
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
                operation="catalog.resources.update",
                method="PATCH",
                route=f"/v1/resources/{resource_id}",
            )
            outcome = IdempotencyService().run_atomic(
                scope,
                idempotency_key,
                {
                    "values": _normalize_for_fingerprint(normalized),
                    "if_match": expected_etag,
                },
                lambda: (200, {"body": (snap := _apply()).body, "etag": snap.etag}),
            )
            return ResourceSnapshot(outcome.body["body"], outcome.body["etag"]), outcome.replayed
        except (
            CredentialAuthenticationRequired,
            CredentialPermissionDenied,
            ResourceNotFound,
            ResourceValidation,
            ResourceConflict,
            ResourceStateConflict,
            ResourcePreconditionRequired,
            StaleResource,
            ResourceEntitlementRequired,
            IdempotencyKeyInvalid,
            IdempotencyKeyReused,
            IdempotencyInProgress,
        ):
            raise
        except (OperationalError, InterfaceError) as error:
            raise _database_failure(error) from error

    def transition(
        self,
        token,
        workspace_id,
        resource_id,
        action: str,
        source,
        request_id,
        *,
        expected_etag=None,
        idempotency_key=None,
    ) -> tuple[ResourceSnapshot, bool]:
        try:
            account_id = self.current_account_id(token)
            membership = owner_membership_for(account_id, workspace_id, WRITE_RESOURCES)
            if membership is None:
                raise ResourceNotFound
            admission = self.admission.admit("write", account_id, workspace_id, source)
            if not admission.allowed:
                raise RateLimited(admission.retry_after)
            _require_resource_entitlement(workspace_id)
            expected_version = _parse_expected_version(expected_etag, required=False)

            def _apply():
                self.locks.set_timeout()
                locked_acct = self.locked_account_id(token)
                locked_member = owner_membership_for(
                    locked_acct, workspace_id, WRITE_RESOURCES, lock=True
                )
                if locked_member is None:
                    raise ResourceNotFound
                _require_resource_entitlement(workspace_id)
                return _transition_resource_record(
                    workspace_id,
                    resource_id,
                    action,
                    expected_version,
                    request_id,
                    actor_type="member",
                    actor_id=locked_member,
                )

            if idempotency_key is None:
                with transaction.atomic(durable=True):
                    return _apply(), False

            scope = IdempotencyScope(
                workspace_id=workspace_id,
                caller_type="member",
                caller_id=membership,
                operation=f"catalog.resources.{action}",
                method="POST",
                route=f"/v1/resources/{resource_id}/{action}",
            )
            outcome = IdempotencyService().run_atomic(
                scope,
                idempotency_key,
                {"action": action, "if_match": expected_etag},
                lambda: (200, {"body": (snap := _apply()).body, "etag": snap.etag}),
            )
            return ResourceSnapshot(outcome.body["body"], outcome.body["etag"]), outcome.replayed
        except (
            AuthenticationRequired,
            ResourceNotFound,
            ResourceValidation,
            ResourceStateConflict,
            StaleResource,
            ResourceEntitlementRequired,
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

    def transition_by_credential(
        self,
        credential_id,
        workspace_id,
        resource_id,
        action: str,
        request_id,
        *,
        expected_etag=None,
        idempotency_key=None,
    ) -> tuple[ResourceSnapshot, bool]:
        try:
            _require_resource_entitlement(workspace_id)
            expected_version = _parse_expected_version(expected_etag, required=False)

            def _apply():
                self.locks.set_timeout()
                if not lock_workspace(workspace_id):
                    raise ResourceNotFound
                require_active_credential(credential_id, workspace_id, "catalog:write", lock=True)
                _require_resource_entitlement(workspace_id)
                return _transition_resource_record(
                    workspace_id,
                    resource_id,
                    action,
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
                operation=f"catalog.resources.{action}",
                method="POST",
                route=f"/v1/resources/{resource_id}/{action}",
            )
            outcome = IdempotencyService().run_atomic(
                scope,
                idempotency_key,
                {"action": action, "if_match": expected_etag},
                lambda: (200, {"body": (snap := _apply()).body, "etag": snap.etag}),
            )
            return ResourceSnapshot(outcome.body["body"], outcome.body["etag"]), outcome.replayed
        except (
            CredentialAuthenticationRequired,
            CredentialPermissionDenied,
            ResourceNotFound,
            ResourceValidation,
            ResourceStateConflict,
            StaleResource,
            ResourceEntitlementRequired,
            IdempotencyKeyInvalid,
            IdempotencyKeyReused,
            IdempotencyInProgress,
        ):
            raise
        except (OperationalError, InterfaceError) as error:
            raise _database_failure(error) from error
