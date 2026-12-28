from datetime import UTC, timedelta

from django.db import DatabaseError, IntegrityError, InterfaceError, OperationalError, transaction
from django.db.models import Exists, OuterRef, Q
from django.utils import timezone

from apps.catalog.application.ports import (
    ProviderAssignmentPage,
    ProviderConflict,
    ProviderNotFound,
    ProviderPage,
    ProviderPreconditionRequired,
    ProviderSnapshot,
    ProviderValidation,
    RateLimited,
    StaleProvider,
    Unavailable,
)
from apps.catalog.domain.profile import format_etag, parse_etag
from apps.catalog.domain.providers import (
    validate_assignment_create,
    validate_department_assignment_create,
    validate_department_assignment_patch,
    validate_provider_create,
    validate_provider_patch,
)
from apps.catalog.models import (
    DepartmentProviderAssignment,
    Location,
    Provider,
    ProviderAssignment,
    Service,
)
from apps.identity.application.ports import AuthenticationRequired, DependencyUnavailable
from apps.integrations.application.events import record_event
from apps.integrations.application.idempotency import (
    IdempotencyInProgress,
    IdempotencyKeyInvalid,
    IdempotencyKeyReused,
    IdempotencyScope,
    IdempotencyService,
)
from apps.workspaces.application.audit import record_org_assignment_audit
from apps.workspaces.application.permissions import (
    lock_workspace,
    membership_account_id,
    memberships_granting,
    owner_membership_for,
    resolve_membership_scope,
    validate_active_org_scope,
)
from apps.workspaces.domain.permissions import READ_PROVIDERS, WRITE_PROVIDERS
from modora.api.pagination import SignedCursorCodec

_PROVIDER_CURSOR = SignedCursorCodec("catalog.providers.cursor")
_ASSIGNMENT_CURSOR = SignedCursorCodec("catalog.assignments.cursor")
_DEPT_ASSIGNMENT_CURSOR = SignedCursorCodec("catalog.dept_assignments.cursor")


def _iso_utc(dt):
    return dt.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _database_failure(error):
    cause = error.__cause__
    return Unavailable(retry_after=1 if getattr(cause, "sqlstate", None) == "55P03" else None)


def provider_body(provider: Provider) -> dict:
    return {
        "id": str(provider.pk),
        "workspace_id": str(provider.workspace_id),
        "membership_id": str(provider.membership_id) if provider.membership_id else None,
        "display_name": dict(provider.display_name or {}),
        "is_active": provider.is_active,
        "version": provider.version,
        "created_at": _iso_utc(provider.created_at),
        "updated_at": _iso_utc(provider.updated_at),
    }


def provider_snapshot(provider: Provider) -> ProviderSnapshot:
    return ProviderSnapshot(provider_body(provider), format_etag(provider.version))


def assignment_body(assignment: ProviderAssignment) -> dict:
    return {
        "id": str(assignment.pk),
        "workspace_id": str(assignment.workspace_id),
        "provider_id": str(assignment.provider_id),
        "service_id": str(assignment.service_id),
        "location_id": str(assignment.location_id),
        "created_at": _iso_utc(assignment.created_at),
    }


def department_assignment_body(assignment: DepartmentProviderAssignment) -> dict:
    return {
        "id": str(assignment.pk),
        "workspace_id": str(assignment.workspace_id),
        "provider_id": str(assignment.provider_id),
        "branch_id": str(assignment.branch_id),
        "department_id": str(assignment.department_id),
        "is_primary": assignment.is_primary,
        "version": assignment.version,
        "created_at": _iso_utc(assignment.created_at),
        "updated_at": _iso_utc(assignment.updated_at),
    }


def department_assignment_snapshot(assignment: DepartmentProviderAssignment) -> ProviderSnapshot:
    return ProviderSnapshot(department_assignment_body(assignment), format_etag(assignment.version))


def _emit_provider_event(provider: Provider, *, event_type: str, request_id, actor_type, actor_id):
    timestamp = _iso_utc(provider.updated_at)
    record_event(
        workspace_id=provider.workspace_id,
        event_type=event_type,
        version=1,
        occurred_at=provider.updated_at,
        request_id=request_id,
        actor_type=actor_type,
        actor_id=actor_id,
        data={
            "object": "provider",
            "id": str(provider.pk),
            "membership_id": str(provider.membership_id) if provider.membership_id else None,
            "is_active": provider.is_active,
            "updated_at": timestamp,
        },
    )


def _emit_assignment_event(
    *,
    workspace_id,
    assignment_id,
    provider_id,
    service_id,
    location_id,
    occurred_at,
    event_type: str,
    request_id,
    actor_type,
    actor_id,
):
    timestamp = _iso_utc(occurred_at)
    record_event(
        workspace_id=workspace_id,
        event_type=event_type,
        version=1,
        occurred_at=occurred_at,
        request_id=request_id,
        actor_type=actor_type,
        actor_id=actor_id,
        data={
            "object": "provider_assignment",
            "id": str(assignment_id),
            "provider_id": str(provider_id),
            "service_id": str(service_id),
            "location_id": str(location_id),
            "updated_at": timestamp,
        },
    )


def _emit_department_assignment_event(
    *,
    workspace_id,
    assignment_id,
    provider_id,
    branch_id,
    department_id,
    is_primary: bool,
    version: int,
    occurred_at,
    action: str,
    request_id,
    actor_type: str,
    actor_id,
):
    timestamp = _iso_utc(occurred_at)
    record_event(
        workspace_id=workspace_id,
        event_type="assignment.changed",
        version=1,
        occurred_at=occurred_at,
        request_id=request_id,
        actor_type=actor_type,
        actor_id=actor_id,
        data={
            "object": "department_provider_assignment",
            "action": action,
            "id": str(assignment_id),
            "provider_id": str(provider_id),
            "branch_id": str(branch_id),
            "department_id": str(department_id),
            "is_primary": is_primary,
            "version": version,
            "updated_at": timestamp,
        },
    )
    record_org_assignment_audit(
        workspace_id,
        actor_id,
        action="assignment.changed",
        occurred_at=occurred_at,
        request_id=request_id,
        metadata={
            "assignment_id": str(assignment_id),
            "provider_id": str(provider_id),
            "branch_id": str(branch_id),
            "department_id": str(department_id),
            "action": action,
            "is_primary": is_primary,
            "version": version,
            "actor_type": actor_type,
        },
    )


def _scope_allows_filter(scope, branch_id, department_id) -> bool:
    if scope.is_workspace_wide:
        return True
    if branch_id is not None and branch_id != scope.branch_id:
        return False
    return not (
        department_id is not None
        and scope.department_id is not None
        and department_id != scope.department_id
    )


def _resolve_org_filters(scope, filters: dict) -> dict:
    effective = dict(filters)
    req_branch = effective.get("branch_id")
    req_dept = effective.get("department_id")
    if not _scope_allows_filter(scope, req_branch, req_dept):
        raise ProviderNotFound
    if not scope.is_workspace_wide:
        effective["branch_id"] = scope.branch_id
        if scope.department_id is not None:
            effective["department_id"] = scope.department_id
    return effective


def _provider_org_filter(workspace_id, *, branch_id=None, department_id=None) -> Q:
    if branch_id is None and department_id is None:
        return Q()
    dept_kwargs = {"workspace_id": workspace_id, "provider_id": OuterRef("pk")}
    loc_kwargs = {"workspace_id": workspace_id, "provider_id": OuterRef("pk")}
    if branch_id is not None:
        dept_kwargs["branch_id"] = branch_id
        loc_kwargs["location__branch_id"] = branch_id
    if department_id is not None:
        dept_kwargs["department_id"] = department_id
        loc_kwargs["location__department_id"] = department_id
    return Q(Exists(DepartmentProviderAssignment.objects.filter(**dept_kwargs))) | Q(
        Exists(ProviderAssignment.objects.filter(**loc_kwargs))
    )


def _parse_expected_version(expected_etag):
    if expected_etag is None:
        raise ProviderPreconditionRequired
    try:
        parsed = parse_etag(expected_etag)
    except ValueError as err:
        raise ProviderValidation([("if_match", "invalid")]) from err
    if parsed == "*":
        raise ProviderValidation([("if_match", "invalid")])
    return parsed


def _paginate_queryset(qs, codec: SignedCursorCodec, workspace_id, limit: int, cursor: str | None):
    direction = None
    if cursor is not None:
        try:
            direction, anchor_created_at, anchor_id = codec.decode(cursor, workspace_id)
        except ValueError as err:
            raise ProviderValidation([("cursor", "invalid")]) from err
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

    first = rows[0]
    last = rows[-1]
    if direction == "previous":
        has_next = True
        has_previous = has_more
    else:
        has_next = has_more
        has_previous = direction == "next"

    next_cursor = codec.encode(workspace_id, "next", last.created_at, last.pk) if has_next else None
    prev_cursor = (
        codec.encode(workspace_id, "previous", first.created_at, first.pk) if has_previous else None
    )
    return rows, next_cursor, prev_cursor


def _list_providers_page(
    workspace_id, *, limit: int, cursor: str | None, filters: dict
) -> ProviderPage:
    qs = Provider.objects.filter(workspace_id=workspace_id)
    if "is_active" in filters:
        qs = qs.filter(is_active=filters["is_active"])
    branch_id = filters.get("branch_id")
    department_id = filters.get("department_id")
    if branch_id is not None or department_id is not None:
        qs = qs.filter(
            _provider_org_filter(workspace_id, branch_id=branch_id, department_id=department_id)
        )
    rows, next_cursor, prev_cursor = _paginate_queryset(
        qs, _PROVIDER_CURSOR, workspace_id, limit, cursor
    )
    return ProviderPage(
        results=tuple(provider_body(row) for row in rows),
        next=next_cursor,
        previous=prev_cursor,
    )


def _list_assignments_page(
    workspace_id, *, limit: int, cursor: str | None, filters: dict
) -> ProviderAssignmentPage:
    qs = ProviderAssignment.objects.filter(workspace_id=workspace_id)
    for key in ("provider_id", "service_id", "location_id"):
        if key in filters:
            qs = qs.filter(**{key: filters[key]})
    if "branch_id" in filters:
        qs = qs.filter(location__branch_id=filters["branch_id"])
    if "department_id" in filters:
        qs = qs.filter(location__department_id=filters["department_id"])
    rows, next_cursor, prev_cursor = _paginate_queryset(
        qs, _ASSIGNMENT_CURSOR, workspace_id, limit, cursor
    )
    return ProviderAssignmentPage(
        results=tuple(assignment_body(row) for row in rows),
        next=next_cursor,
        previous=prev_cursor,
    )


def _list_department_assignments_page(
    workspace_id, *, limit: int, cursor: str | None, filters: dict
) -> ProviderAssignmentPage:
    qs = DepartmentProviderAssignment.objects.filter(workspace_id=workspace_id)
    for key in ("provider_id", "branch_id", "department_id", "is_primary"):
        if key in filters:
            qs = qs.filter(**{key: filters[key]})
    rows, next_cursor, prev_cursor = _paginate_queryset(
        qs, _DEPT_ASSIGNMENT_CURSOR, workspace_id, limit, cursor
    )
    return ProviderAssignmentPage(
        results=tuple(department_assignment_body(row) for row in rows),
        next=next_cursor,
        previous=prev_cursor,
    )


def _demote_other_primary(workspace_id, provider_id, *, exclude_id=None, now):
    qs = DepartmentProviderAssignment.objects.select_for_update().filter(
        workspace_id=workspace_id,
        provider_id=provider_id,
        is_primary=True,
    )
    if exclude_id is not None:
        qs = qs.exclude(pk=exclude_id)
    for other in qs:
        other.is_primary = False
        other.version += 1
        other.updated_at = max(now, other.updated_at + timedelta(microseconds=1))
        other.save(update_fields=["is_primary", "version", "updated_at"])


def _create_department_assignment_record(
    workspace_id,
    normalized: dict,
    request_id,
    *,
    actor_type: str,
    actor_id,
) -> ProviderSnapshot:
    provider_id = normalized["provider_id"]
    branch_id = normalized["branch_id"]
    department_id = normalized["department_id"]
    is_primary = normalized["is_primary"]

    if not validate_active_org_scope(workspace_id, branch_id, department_id):
        raise ProviderValidation([("department_id", "invalid")])

    provider = (
        Provider.objects.select_for_update()
        .filter(pk=provider_id, workspace_id=workspace_id)
        .first()
    )
    if provider is None:
        raise ProviderNotFound
    if not provider.is_active:
        raise ProviderConflict

    if DepartmentProviderAssignment.objects.filter(
        workspace_id=workspace_id,
        provider_id=provider_id,
        department_id=department_id,
    ).exists():
        raise ProviderConflict

    now = timezone.now()
    if is_primary:
        _demote_other_primary(workspace_id, provider_id, now=now)

    try:
        assignment = DepartmentProviderAssignment.objects.create(
            workspace_id=workspace_id,
            provider_id=provider_id,
            branch_id=branch_id,
            department_id=department_id,
            is_primary=is_primary,
            version=1,
            created_at=now,
            updated_at=now,
        )
    except IntegrityError as err:
        raise ProviderConflict from err

    _emit_department_assignment_event(
        workspace_id=workspace_id,
        assignment_id=assignment.pk,
        provider_id=provider_id,
        branch_id=branch_id,
        department_id=department_id,
        is_primary=assignment.is_primary,
        version=assignment.version,
        occurred_at=assignment.updated_at,
        action="assigned",
        request_id=request_id,
        actor_type=actor_type,
        actor_id=actor_id,
    )
    return department_assignment_snapshot(assignment)


def _update_department_assignment_record(
    workspace_id,
    assignment_id,
    normalized: dict,
    expected_version: int,
    request_id,
    *,
    actor_type: str,
    actor_id,
) -> ProviderSnapshot:
    provider_id = (
        DepartmentProviderAssignment.objects.filter(pk=assignment_id, workspace_id=workspace_id)
        .values_list("provider_id", flat=True)
        .first()
    )
    if provider_id is None:
        raise ProviderNotFound

    provider = (
        Provider.objects.select_for_update()
        .filter(pk=provider_id, workspace_id=workspace_id)
        .first()
    )
    if provider is None:
        raise ProviderNotFound

    assignment = (
        DepartmentProviderAssignment.objects.select_for_update()
        .filter(pk=assignment_id, workspace_id=workspace_id)
        .first()
    )
    if assignment is None:
        raise ProviderNotFound
    if assignment.version != expected_version:
        raise StaleProvider

    new_is_primary = normalized["is_primary"]
    if assignment.is_primary == new_is_primary:
        return department_assignment_snapshot(assignment)

    now = timezone.now()
    if new_is_primary:
        _demote_other_primary(workspace_id, provider_id, exclude_id=assignment.pk, now=now)

    assignment.is_primary = new_is_primary
    assignment.version += 1
    assignment.updated_at = max(now, assignment.updated_at + timedelta(microseconds=1))
    assignment.save(update_fields=["is_primary", "version", "updated_at"])

    _emit_department_assignment_event(
        workspace_id=workspace_id,
        assignment_id=assignment.pk,
        provider_id=assignment.provider_id,
        branch_id=assignment.branch_id,
        department_id=assignment.department_id,
        is_primary=assignment.is_primary,
        version=assignment.version,
        occurred_at=assignment.updated_at,
        action="updated",
        request_id=request_id,
        actor_type=actor_type,
        actor_id=actor_id,
    )
    return department_assignment_snapshot(assignment)


def _delete_department_assignment_record(
    workspace_id,
    assignment_id,
    request_id,
    *,
    actor_type: str,
    actor_id,
):
    assignment = (
        DepartmentProviderAssignment.objects.select_for_update()
        .filter(pk=assignment_id, workspace_id=workspace_id)
        .first()
    )
    if assignment is None:
        raise ProviderNotFound

    provider_id = assignment.provider_id
    branch_id = assignment.branch_id
    department_id = assignment.department_id
    is_primary = assignment.is_primary
    version = assignment.version
    assignment.delete()

    _emit_department_assignment_event(
        workspace_id=workspace_id,
        assignment_id=assignment_id,
        provider_id=provider_id,
        branch_id=branch_id,
        department_id=department_id,
        is_primary=is_primary,
        version=version,
        occurred_at=timezone.now(),
        action="unassigned",
        request_id=request_id,
        actor_type=actor_type,
        actor_id=actor_id,
    )


def shared_provider_context(workspace_id, provider_id):
    """Return (linked_account_id, shared_active_provider_ids) for conflict checks."""
    linked_account_id = (
        Provider.objects.filter(pk=provider_id, workspace_id=workspace_id)
        .values_list("linked_account_id", flat=True)
        .first()
    )
    if linked_account_id is None:
        return None, (provider_id,)
    shared_ids = set(
        Provider.objects.filter(linked_account_id=linked_account_id, is_active=True).values_list(
            "id", flat=True
        )
    )
    shared_ids.add(provider_id)
    return linked_account_id, tuple(sorted(shared_ids))


def provider_status_in_workspace(workspace_id, provider_id) -> str | None:
    """Return 'active', 'inactive', or None if provider does not belong to workspace_id."""
    is_active = (
        Provider.objects.filter(pk=provider_id, workspace_id=workspace_id)
        .values_list("is_active", flat=True)
        .first()
    )
    if is_active is None:
        return None
    return "active" if is_active else "inactive"


def _create_provider_record(
    workspace_id,
    normalized: dict,
    membership_id,
    request_id,
    *,
    actor_type,
    actor_id,
) -> ProviderSnapshot:
    linked_account_id = None
    if membership_id is not None:
        linked_account_id = membership_account_id(workspace_id, membership_id)
        if linked_account_id is None:
            raise ProviderNotFound
    now = timezone.now()
    try:
        provider = Provider.objects.create(
            workspace_id=workspace_id,
            membership_id=membership_id,
            linked_account_id=linked_account_id,
            display_name=normalized["display_name"],
            is_active=normalized.get("is_active", True),
            version=1,
            created_at=now,
            updated_at=now,
        )
    except IntegrityError as err:
        raise ProviderConflict from err
    _emit_provider_event(
        provider,
        event_type="provider.created",
        request_id=request_id,
        actor_type=actor_type,
        actor_id=actor_id,
    )
    return provider_snapshot(provider)


def _update_provider_record(
    workspace_id,
    provider_id,
    normalized: dict,
    expected_version: int,
    request_id,
    *,
    actor_type,
    actor_id,
) -> ProviderSnapshot:
    provider = (
        Provider.objects.select_for_update()
        .filter(pk=provider_id, workspace_id=workspace_id)
        .first()
    )
    if provider is None:
        raise ProviderNotFound
    if provider.version != expected_version:
        raise StaleProvider

    changes = {
        field: value for field, value in normalized.items() if getattr(provider, field) != value
    }
    if "membership_id" in changes:
        new_member_id = changes["membership_id"]
        if new_member_id is None:
            changes["linked_account_id"] = None
        else:
            resolved_account = membership_account_id(workspace_id, new_member_id)
            if resolved_account is None:
                raise ProviderValidation([("membership_id", "invalid")])
            changes["linked_account_id"] = resolved_account
    if changes:
        for field, value in changes.items():
            setattr(provider, field, value)
        provider.version += 1
        provider.updated_at = max(timezone.now(), provider.updated_at + timedelta(microseconds=1))
        provider.save(update_fields=[*changes, "version", "updated_at"])
        _emit_provider_event(
            provider,
            event_type="provider.updated",
            request_id=request_id,
            actor_type=actor_type,
            actor_id=actor_id,
        )
    return provider_snapshot(provider)


def _create_assignment_record(
    workspace_id,
    normalized: dict,
    request_id,
    *,
    actor_type,
    actor_id,
) -> dict:
    provider_id = normalized["provider_id"]
    service_id = normalized["service_id"]
    location_id = normalized["location_id"]

    if not (
        Provider.objects.filter(pk=provider_id, workspace_id=workspace_id).exists()
        and Service.objects.filter(pk=service_id, workspace_id=workspace_id).exists()
        and Location.objects.filter(pk=location_id, workspace_id=workspace_id).exists()
    ):
        raise ProviderNotFound

    now = timezone.now()
    try:
        assignment = ProviderAssignment.objects.create(
            workspace_id=workspace_id,
            provider_id=provider_id,
            service_id=service_id,
            location_id=location_id,
            created_at=now,
        )
    except IntegrityError as err:
        raise ProviderConflict from err

    _emit_assignment_event(
        workspace_id=workspace_id,
        assignment_id=assignment.pk,
        provider_id=provider_id,
        service_id=service_id,
        location_id=location_id,
        occurred_at=now,
        event_type="provider.assigned",
        request_id=request_id,
        actor_type=actor_type,
        actor_id=actor_id,
    )
    return assignment_body(assignment)


def _delete_assignment_record(
    workspace_id,
    assignment_id,
    request_id,
    *,
    actor_type,
    actor_id,
):
    assignment = (
        ProviderAssignment.objects.select_for_update()
        .filter(pk=assignment_id, workspace_id=workspace_id)
        .first()
    )
    if assignment is None:
        raise ProviderNotFound

    provider_id = assignment.provider_id
    service_id = assignment.service_id
    location_id = assignment.location_id
    assignment.delete()

    _emit_assignment_event(
        workspace_id=workspace_id,
        assignment_id=assignment_id,
        provider_id=provider_id,
        service_id=service_id,
        location_id=location_id,
        occurred_at=timezone.now(),
        event_type="provider.unassigned",
        request_id=request_id,
        actor_type=actor_type,
        actor_id=actor_id,
    )


class ProviderService:
    def __init__(self, current_account_id, locked_account_id, admission, locks):
        self.current_account_id = current_account_id
        self.locked_account_id = locked_account_id
        self.admission = admission
        self.locks = locks

    def list_providers(
        self, token, workspace_id, source="local", *, limit=25, cursor=None, filters=None
    ) -> ProviderPage:
        try:
            account_id = self.current_account_id(token)
            scope = resolve_membership_scope(account_id, workspace_id, READ_PROVIDERS)
            if scope is None:
                raise ProviderNotFound
            effective_filters = _resolve_org_filters(scope, filters or {})
            admission = self.admission.admit("read", account_id, workspace_id, source)
            if not admission.allowed:
                raise RateLimited(admission.retry_after)
            return _list_providers_page(
                workspace_id, limit=limit, cursor=cursor, filters=effective_filters
            )
        except (ProviderNotFound, ProviderValidation, RateLimited):
            raise
        except DatabaseError as error:
            raise _database_failure(error) from error
        except DependencyUnavailable as error:
            raise Unavailable from error

    def list_providers_by_credential(
        self, workspace_id, *, limit=25, cursor=None, filters=None
    ) -> ProviderPage:
        try:
            return _list_providers_page(
                workspace_id, limit=limit, cursor=cursor, filters=filters or {}
            )
        except ProviderValidation:
            raise
        except DatabaseError as error:
            raise _database_failure(error) from error

    def read_provider(self, token, workspace_id, provider_id, source="local") -> ProviderSnapshot:
        try:
            account_id = self.current_account_id(token)
            scope = resolve_membership_scope(account_id, workspace_id, READ_PROVIDERS)
            if scope is None:
                raise ProviderNotFound
            admission = self.admission.admit("read", account_id, workspace_id, source)
            if not admission.allowed:
                raise RateLimited(admission.retry_after)
            qs = Provider.objects.filter(pk=provider_id, workspace_id=workspace_id)
            if not scope.is_workspace_wide:
                qs = qs.filter(
                    _provider_org_filter(
                        workspace_id,
                        branch_id=scope.branch_id,
                        department_id=scope.department_id,
                    )
                )
            provider = qs.first()
            if provider is None:
                raise ProviderNotFound
            return provider_snapshot(provider)
        except (ProviderNotFound, RateLimited):
            raise
        except DatabaseError as error:
            raise _database_failure(error) from error
        except DependencyUnavailable as error:
            raise Unavailable from error

    def read_provider_by_credential(self, workspace_id, provider_id) -> ProviderSnapshot:
        try:
            provider = Provider.objects.filter(pk=provider_id, workspace_id=workspace_id).first()
            if provider is None:
                raise ProviderNotFound
            return provider_snapshot(provider)
        except ProviderNotFound:
            raise
        except DatabaseError as error:
            raise _database_failure(error) from error

    def create_provider(
        self,
        token,
        workspace_id,
        values,
        source,
        request_id,
        *,
        idempotency_key=None,
    ) -> tuple[ProviderSnapshot, bool]:
        try:
            account_id = self.current_account_id(token)
            member_id = owner_membership_for(account_id, workspace_id, WRITE_PROVIDERS)
            if member_id is None:
                raise ProviderNotFound
            normalized, errors = validate_provider_create(values, allow_link_current_member=True)
            if errors:
                raise ProviderValidation(errors)
            admission = self.admission.admit("write", account_id, workspace_id, source)
            if not admission.allowed:
                raise RateLimited(admission.retry_after)

            resolved_membership = (
                member_id
                if normalized.get("link_current_member")
                else normalized.get("membership_id")
            )

            def _apply():
                self.locks.set_timeout()
                if self.locked_account_id(token) != account_id:
                    raise AuthenticationRequired
                locked_member_id = owner_membership_for(
                    account_id, workspace_id, WRITE_PROVIDERS, lock=True
                )
                if locked_member_id is None:
                    raise ProviderNotFound
                return _create_provider_record(
                    workspace_id,
                    normalized,
                    resolved_membership,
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
                operation="catalog.providers.create",
                method="POST",
                route="/v1/providers",
            )
            fingerprint = {
                "display_name": normalized["display_name"],
                "membership_id": str(resolved_membership) if resolved_membership else None,
                "is_active": normalized.get("is_active", True),
            }
            outcome = IdempotencyService().run_atomic(
                scope,
                idempotency_key,
                fingerprint,
                lambda: (201, {"body": (snap := _apply()).body, "etag": snap.etag}),
            )
            return ProviderSnapshot(outcome.body["body"], outcome.body["etag"]), outcome.replayed
        except (
            AuthenticationRequired,
            ProviderNotFound,
            ProviderValidation,
            ProviderConflict,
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

    def create_provider_by_credential(
        self,
        credential_id,
        workspace_id,
        values,
        request_id,
        *,
        idempotency_key=None,
    ) -> tuple[ProviderSnapshot, bool]:
        try:
            normalized, errors = validate_provider_create(values, allow_link_current_member=False)
            if errors:
                raise ProviderValidation(errors)
            resolved_membership = normalized.get("membership_id")

            def _apply():
                self.locks.set_timeout()
                if not lock_workspace(workspace_id):
                    raise ProviderNotFound
                return _create_provider_record(
                    workspace_id,
                    normalized,
                    resolved_membership,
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
                operation="catalog.providers.create",
                method="POST",
                route="/v1/providers",
            )
            fingerprint = {
                "display_name": normalized["display_name"],
                "membership_id": str(resolved_membership) if resolved_membership else None,
                "is_active": normalized.get("is_active", True),
            }
            outcome = IdempotencyService().run_atomic(
                scope,
                idempotency_key,
                fingerprint,
                lambda: (201, {"body": (snap := _apply()).body, "etag": snap.etag}),
            )
            return ProviderSnapshot(outcome.body["body"], outcome.body["etag"]), outcome.replayed
        except (
            ProviderNotFound,
            ProviderValidation,
            ProviderConflict,
            IdempotencyKeyInvalid,
            IdempotencyKeyReused,
            IdempotencyInProgress,
        ):
            raise
        except (OperationalError, InterfaceError) as error:
            raise _database_failure(error) from error

    def update_provider(
        self,
        token,
        workspace_id,
        provider_id,
        values,
        expected_etag,
        source,
        request_id,
        *,
        idempotency_key=None,
    ) -> tuple[ProviderSnapshot, bool]:
        try:
            account_id = self.current_account_id(token)
            member_id = owner_membership_for(account_id, workspace_id, WRITE_PROVIDERS)
            if member_id is None:
                raise ProviderNotFound
            expected_version = _parse_expected_version(expected_etag)
            normalized, errors = validate_provider_patch(values)
            if errors:
                raise ProviderValidation(errors)
            admission = self.admission.admit("write", account_id, workspace_id, source)
            if not admission.allowed:
                raise RateLimited(admission.retry_after)

            def _apply():
                self.locks.set_timeout()
                if self.locked_account_id(token) != account_id:
                    raise AuthenticationRequired
                locked_member_id = owner_membership_for(
                    account_id, workspace_id, WRITE_PROVIDERS, lock=True
                )
                if locked_member_id is None:
                    raise ProviderNotFound
                return _update_provider_record(
                    workspace_id,
                    provider_id,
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
                operation="catalog.providers.update",
                method="PATCH",
                route=f"/v1/providers/{provider_id}",
            )
            outcome = IdempotencyService().run_atomic(
                scope,
                idempotency_key,
                {"values": normalized, "if_match": expected_etag},
                lambda: (200, {"body": (snap := _apply()).body, "etag": snap.etag}),
            )
            return ProviderSnapshot(outcome.body["body"], outcome.body["etag"]), outcome.replayed
        except (
            AuthenticationRequired,
            ProviderNotFound,
            ProviderValidation,
            StaleProvider,
            ProviderPreconditionRequired,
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

    def update_provider_by_credential(
        self,
        credential_id,
        workspace_id,
        provider_id,
        values,
        expected_etag,
        request_id,
        *,
        idempotency_key=None,
    ) -> tuple[ProviderSnapshot, bool]:
        try:
            expected_version = _parse_expected_version(expected_etag)
            normalized, errors = validate_provider_patch(values)
            if errors:
                raise ProviderValidation(errors)

            def _apply():
                self.locks.set_timeout()
                if not lock_workspace(workspace_id):
                    raise ProviderNotFound
                return _update_provider_record(
                    workspace_id,
                    provider_id,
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
                operation="catalog.providers.update",
                method="PATCH",
                route=f"/v1/providers/{provider_id}",
            )
            outcome = IdempotencyService().run_atomic(
                scope,
                idempotency_key,
                {"values": normalized, "if_match": expected_etag},
                lambda: (200, {"body": (snap := _apply()).body, "etag": snap.etag}),
            )
            return ProviderSnapshot(outcome.body["body"], outcome.body["etag"]), outcome.replayed
        except (
            ProviderNotFound,
            ProviderValidation,
            StaleProvider,
            ProviderPreconditionRequired,
            IdempotencyKeyInvalid,
            IdempotencyKeyReused,
            IdempotencyInProgress,
        ):
            raise
        except (OperationalError, InterfaceError) as error:
            raise _database_failure(error) from error

    def list_assignments(
        self, token, workspace_id, source="local", *, limit=25, cursor=None, filters=None
    ) -> ProviderAssignmentPage:
        try:
            account_id = self.current_account_id(token)
            scope = resolve_membership_scope(account_id, workspace_id, READ_PROVIDERS)
            if scope is None:
                raise ProviderNotFound
            effective_filters = _resolve_org_filters(scope, filters or {})
            admission = self.admission.admit("read", account_id, workspace_id, source)
            if not admission.allowed:
                raise RateLimited(admission.retry_after)
            return _list_assignments_page(
                workspace_id, limit=limit, cursor=cursor, filters=effective_filters
            )
        except (ProviderNotFound, ProviderValidation, RateLimited):
            raise
        except DatabaseError as error:
            raise _database_failure(error) from error
        except DependencyUnavailable as error:
            raise Unavailable from error

    def list_assignments_by_credential(
        self, workspace_id, *, limit=25, cursor=None, filters=None
    ) -> ProviderAssignmentPage:
        try:
            return _list_assignments_page(
                workspace_id, limit=limit, cursor=cursor, filters=filters or {}
            )
        except ProviderValidation:
            raise
        except DatabaseError as error:
            raise _database_failure(error) from error

    def create_assignment(
        self,
        token,
        workspace_id,
        values,
        source,
        request_id,
        *,
        idempotency_key=None,
    ) -> tuple[dict, bool]:
        try:
            account_id = self.current_account_id(token)
            member_id = owner_membership_for(account_id, workspace_id, WRITE_PROVIDERS)
            if member_id is None:
                raise ProviderNotFound
            normalized, errors = validate_assignment_create(values)
            if errors:
                raise ProviderValidation(errors)
            admission = self.admission.admit("write", account_id, workspace_id, source)
            if not admission.allowed:
                raise RateLimited(admission.retry_after)

            def _apply():
                self.locks.set_timeout()
                if self.locked_account_id(token) != account_id:
                    raise AuthenticationRequired
                locked_member_id = owner_membership_for(
                    account_id, workspace_id, WRITE_PROVIDERS, lock=True
                )
                if locked_member_id is None:
                    raise ProviderNotFound
                return _create_assignment_record(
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
                operation="catalog.provider_assignments.create",
                method="POST",
                route="/v1/provider_assignments",
            )
            fingerprint = {k: str(v) for k, v in normalized.items()}
            outcome = IdempotencyService().run_atomic(
                scope,
                idempotency_key,
                fingerprint,
                lambda: (201, _apply()),
            )
            return outcome.body, outcome.replayed
        except (
            AuthenticationRequired,
            ProviderNotFound,
            ProviderValidation,
            ProviderConflict,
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

    def create_assignment_by_credential(
        self,
        credential_id,
        workspace_id,
        values,
        request_id,
        *,
        idempotency_key=None,
    ) -> tuple[dict, bool]:
        try:
            normalized, errors = validate_assignment_create(values)
            if errors:
                raise ProviderValidation(errors)

            def _apply():
                self.locks.set_timeout()
                if not lock_workspace(workspace_id):
                    raise ProviderNotFound
                return _create_assignment_record(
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
                operation="catalog.provider_assignments.create",
                method="POST",
                route="/v1/provider_assignments",
            )
            fingerprint = {k: str(v) for k, v in normalized.items()}
            outcome = IdempotencyService().run_atomic(
                scope,
                idempotency_key,
                fingerprint,
                lambda: (201, _apply()),
            )
            return outcome.body, outcome.replayed
        except (
            ProviderNotFound,
            ProviderValidation,
            ProviderConflict,
            IdempotencyKeyInvalid,
            IdempotencyKeyReused,
            IdempotencyInProgress,
        ):
            raise
        except (OperationalError, InterfaceError) as error:
            raise _database_failure(error) from error

    def delete_assignment(self, token, workspace_id, assignment_id, source, request_id):
        try:
            account_id = self.current_account_id(token)
            if not memberships_granting(account_id, workspace_id, WRITE_PROVIDERS).exists():
                raise ProviderNotFound
            admission = self.admission.admit("write", account_id, workspace_id, source)
            if not admission.allowed:
                raise RateLimited(admission.retry_after)
            with transaction.atomic(durable=True):
                self.locks.set_timeout()
                if self.locked_account_id(token) != account_id:
                    raise AuthenticationRequired
                locked_member_id = owner_membership_for(
                    account_id, workspace_id, WRITE_PROVIDERS, lock=True
                )
                if locked_member_id is None:
                    raise ProviderNotFound
                _delete_assignment_record(
                    workspace_id,
                    assignment_id,
                    request_id,
                    actor_type="member",
                    actor_id=locked_member_id,
                )
        except (
            AuthenticationRequired,
            ProviderNotFound,
            RateLimited,
        ):
            raise
        except (OperationalError, InterfaceError) as error:
            raise _database_failure(error) from error
        except DependencyUnavailable as error:
            if isinstance(error.__cause__, DatabaseError):
                raise _database_failure(error.__cause__) from error
            raise Unavailable from error

    def delete_assignment_by_credential(
        self, credential_id, workspace_id, assignment_id, request_id
    ):
        try:
            with transaction.atomic(durable=True):
                self.locks.set_timeout()
                if not lock_workspace(workspace_id):
                    raise ProviderNotFound
                _delete_assignment_record(
                    workspace_id,
                    assignment_id,
                    request_id,
                    actor_type="api_credential",
                    actor_id=credential_id,
                )
        except ProviderNotFound:
            raise
        except (OperationalError, InterfaceError) as error:
            raise _database_failure(error) from error

    def list_department_assignments(
        self, token, workspace_id, source="local", *, limit=25, cursor=None, filters=None
    ) -> ProviderAssignmentPage:
        try:
            account_id = self.current_account_id(token)
            scope = resolve_membership_scope(account_id, workspace_id, READ_PROVIDERS)
            if scope is None:
                raise ProviderNotFound
            effective_filters = _resolve_org_filters(scope, filters or {})
            admission = self.admission.admit("read", account_id, workspace_id, source)
            if not admission.allowed:
                raise RateLimited(admission.retry_after)
            return _list_department_assignments_page(
                workspace_id, limit=limit, cursor=cursor, filters=effective_filters
            )
        except (ProviderNotFound, ProviderValidation, RateLimited):
            raise
        except DatabaseError as error:
            raise _database_failure(error) from error
        except DependencyUnavailable as error:
            raise Unavailable from error

    def list_department_assignments_by_credential(
        self, workspace_id, *, limit=25, cursor=None, filters=None
    ) -> ProviderAssignmentPage:
        try:
            return _list_department_assignments_page(
                workspace_id, limit=limit, cursor=cursor, filters=filters or {}
            )
        except ProviderValidation:
            raise
        except DatabaseError as error:
            raise _database_failure(error) from error

    def create_department_assignment(
        self,
        token,
        workspace_id,
        values,
        source,
        request_id,
        *,
        idempotency_key=None,
    ) -> tuple[ProviderSnapshot, bool]:
        try:
            account_id = self.current_account_id(token)
            member_id = owner_membership_for(account_id, workspace_id, WRITE_PROVIDERS)
            if member_id is None:
                raise ProviderNotFound
            normalized, errors = validate_department_assignment_create(values)
            if errors:
                raise ProviderValidation(errors)
            admission = self.admission.admit("write", account_id, workspace_id, source)
            if not admission.allowed:
                raise RateLimited(admission.retry_after)

            def _apply():
                self.locks.set_timeout()
                if self.locked_account_id(token) != account_id:
                    raise AuthenticationRequired
                locked_member_id = owner_membership_for(
                    account_id, workspace_id, WRITE_PROVIDERS, lock=True
                )
                if locked_member_id is None:
                    raise ProviderNotFound
                return _create_department_assignment_record(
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
                operation="catalog.department_provider_assignments.create",
                method="POST",
                route="/v1/department_provider_assignments",
            )
            fingerprint = {
                "provider_id": str(normalized["provider_id"]),
                "branch_id": str(normalized["branch_id"]),
                "department_id": str(normalized["department_id"]),
                "is_primary": normalized["is_primary"],
            }
            outcome = IdempotencyService().run_atomic(
                scope,
                idempotency_key,
                fingerprint,
                lambda: (201, {"body": (snap := _apply()).body, "etag": snap.etag}),
            )
            return ProviderSnapshot(outcome.body["body"], outcome.body["etag"]), outcome.replayed
        except (
            AuthenticationRequired,
            ProviderNotFound,
            ProviderValidation,
            ProviderConflict,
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

    def create_department_assignment_by_credential(
        self,
        credential_id,
        workspace_id,
        values,
        request_id,
        *,
        idempotency_key=None,
    ) -> tuple[ProviderSnapshot, bool]:
        try:
            normalized, errors = validate_department_assignment_create(values)
            if errors:
                raise ProviderValidation(errors)

            def _apply():
                self.locks.set_timeout()
                if not lock_workspace(workspace_id):
                    raise ProviderNotFound
                return _create_department_assignment_record(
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
                operation="catalog.department_provider_assignments.create",
                method="POST",
                route="/v1/department_provider_assignments",
            )
            fingerprint = {
                "provider_id": str(normalized["provider_id"]),
                "branch_id": str(normalized["branch_id"]),
                "department_id": str(normalized["department_id"]),
                "is_primary": normalized["is_primary"],
            }
            outcome = IdempotencyService().run_atomic(
                scope,
                idempotency_key,
                fingerprint,
                lambda: (201, {"body": (snap := _apply()).body, "etag": snap.etag}),
            )
            return ProviderSnapshot(outcome.body["body"], outcome.body["etag"]), outcome.replayed
        except (
            ProviderNotFound,
            ProviderValidation,
            ProviderConflict,
            IdempotencyKeyInvalid,
            IdempotencyKeyReused,
            IdempotencyInProgress,
        ):
            raise
        except (OperationalError, InterfaceError) as error:
            raise _database_failure(error) from error

    def update_department_assignment(
        self,
        token,
        workspace_id,
        assignment_id,
        values,
        expected_etag,
        source,
        request_id,
        *,
        idempotency_key=None,
    ) -> tuple[ProviderSnapshot, bool]:
        try:
            account_id = self.current_account_id(token)
            member_id = owner_membership_for(account_id, workspace_id, WRITE_PROVIDERS)
            if member_id is None:
                raise ProviderNotFound
            expected_version = _parse_expected_version(expected_etag)
            normalized, errors = validate_department_assignment_patch(values)
            if errors:
                raise ProviderValidation(errors)
            admission = self.admission.admit("write", account_id, workspace_id, source)
            if not admission.allowed:
                raise RateLimited(admission.retry_after)

            def _apply():
                self.locks.set_timeout()
                if self.locked_account_id(token) != account_id:
                    raise AuthenticationRequired
                locked_member_id = owner_membership_for(
                    account_id, workspace_id, WRITE_PROVIDERS, lock=True
                )
                if locked_member_id is None:
                    raise ProviderNotFound
                return _update_department_assignment_record(
                    workspace_id,
                    assignment_id,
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
                operation="catalog.department_provider_assignments.update",
                method="PATCH",
                route=f"/v1/department_provider_assignments/{assignment_id}",
            )
            outcome = IdempotencyService().run_atomic(
                scope,
                idempotency_key,
                {"values": normalized, "if_match": expected_etag},
                lambda: (200, {"body": (snap := _apply()).body, "etag": snap.etag}),
            )
            return ProviderSnapshot(outcome.body["body"], outcome.body["etag"]), outcome.replayed
        except (
            AuthenticationRequired,
            ProviderNotFound,
            ProviderValidation,
            StaleProvider,
            ProviderPreconditionRequired,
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

    def update_department_assignment_by_credential(
        self,
        credential_id,
        workspace_id,
        assignment_id,
        values,
        expected_etag,
        request_id,
        *,
        idempotency_key=None,
    ) -> tuple[ProviderSnapshot, bool]:
        try:
            expected_version = _parse_expected_version(expected_etag)
            normalized, errors = validate_department_assignment_patch(values)
            if errors:
                raise ProviderValidation(errors)

            def _apply():
                self.locks.set_timeout()
                if not lock_workspace(workspace_id):
                    raise ProviderNotFound
                return _update_department_assignment_record(
                    workspace_id,
                    assignment_id,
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
                operation="catalog.department_provider_assignments.update",
                method="PATCH",
                route=f"/v1/department_provider_assignments/{assignment_id}",
            )
            outcome = IdempotencyService().run_atomic(
                scope,
                idempotency_key,
                {"values": normalized, "if_match": expected_etag},
                lambda: (200, {"body": (snap := _apply()).body, "etag": snap.etag}),
            )
            return ProviderSnapshot(outcome.body["body"], outcome.body["etag"]), outcome.replayed
        except (
            ProviderNotFound,
            ProviderValidation,
            StaleProvider,
            ProviderPreconditionRequired,
            IdempotencyKeyInvalid,
            IdempotencyKeyReused,
            IdempotencyInProgress,
        ):
            raise
        except (OperationalError, InterfaceError) as error:
            raise _database_failure(error) from error

    def delete_department_assignment(self, token, workspace_id, assignment_id, source, request_id):
        try:
            account_id = self.current_account_id(token)
            if not memberships_granting(account_id, workspace_id, WRITE_PROVIDERS).exists():
                raise ProviderNotFound
            admission = self.admission.admit("write", account_id, workspace_id, source)
            if not admission.allowed:
                raise RateLimited(admission.retry_after)
            with transaction.atomic(durable=True):
                self.locks.set_timeout()
                if self.locked_account_id(token) != account_id:
                    raise AuthenticationRequired
                locked_member_id = owner_membership_for(
                    account_id, workspace_id, WRITE_PROVIDERS, lock=True
                )
                if locked_member_id is None:
                    raise ProviderNotFound
                _delete_department_assignment_record(
                    workspace_id,
                    assignment_id,
                    request_id,
                    actor_type="member",
                    actor_id=locked_member_id,
                )
        except (
            AuthenticationRequired,
            ProviderNotFound,
            RateLimited,
        ):
            raise
        except (OperationalError, InterfaceError) as error:
            raise _database_failure(error) from error
        except DependencyUnavailable as error:
            if isinstance(error.__cause__, DatabaseError):
                raise _database_failure(error.__cause__) from error
            raise Unavailable from error

    def delete_department_assignment_by_credential(
        self, credential_id, workspace_id, assignment_id, request_id
    ):
        try:
            with transaction.atomic(durable=True):
                self.locks.set_timeout()
                if not lock_workspace(workspace_id):
                    raise ProviderNotFound
                _delete_department_assignment_record(
                    workspace_id,
                    assignment_id,
                    request_id,
                    actor_type="api_credential",
                    actor_id=credential_id,
                )
        except ProviderNotFound:
            raise
        except (OperationalError, InterfaceError) as error:
            raise _database_failure(error) from error
