"""Application service for workspace branches and departments."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from django.db import DatabaseError, IntegrityError, InterfaceError, OperationalError
from django.db.models import Q
from django.utils import timezone

from apps.identity.application.ports import AuthenticationRequired, DependencyUnavailable
from apps.integrations.application.events import record_branch_event, record_department_event
from apps.integrations.application.idempotency import (
    IdempotencyInProgress,
    IdempotencyKeyInvalid,
    IdempotencyKeyReused,
    IdempotencyScope,
    IdempotencyService,
)
from apps.workspaces.application.audit import record_org_audit
from apps.workspaces.application.database import database_failure
from apps.workspaces.application.permissions import (
    WORKSPACE_WIDE_SCOPE,
    memberships_granting,
    resolve_membership_scope,
    scope_allows_branch,
    scope_allows_department,
)
from apps.workspaces.application.ports import RateLimited, StaleSettings, Unavailable
from apps.workspaces.domain.audit import (
    BRANCH_ARCHIVED,
    BRANCH_CREATED,
    BRANCH_UPDATED,
    DEPARTMENT_ARCHIVED,
    DEPARTMENT_CREATED,
    DEPARTMENT_UPDATED,
)
from apps.workspaces.domain.organization import (
    format_org_etag,
    parse_org_etag,
    validate_org_code,
    validate_org_name,
    validate_org_status_filter,
)
from apps.workspaces.domain.permissions import (
    READ_BRANCHES,
    READ_DEPARTMENTS,
    WRITE_BRANCHES,
    WRITE_DEPARTMENTS,
)
from apps.workspaces.models import Branch, Department, Workspace
from modora.api.pagination import SignedCursorCodec

__all__ = [
    "InvalidOrgTransition",
    "OrgConflict",
    "OrgCredentialActor",
    "OrgNotFound",
    "OrgPage",
    "OrgPermissionDenied",
    "OrgPreconditionRequired",
    "OrgSessionActor",
    "OrgSnapshot",
    "OrgValidation",
    "OrganizationService",
    "READ_BRANCHES",
    "READ_DEPARTMENTS",
    "WRITE_BRANCHES",
    "WRITE_DEPARTMENTS",
]


class OrgNotFound(Exception):
    pass


class OrgValidation(Exception):
    def __init__(self, errors: list[tuple[str, str]]):
        super().__init__("validation_error")
        self.errors = errors


class OrgConflict(Exception):
    pass


class InvalidOrgTransition(Exception):
    pass


class OrgPermissionDenied(Exception):
    pass


class OrgPreconditionRequired(Exception):
    pass


@dataclass(frozen=True)
class OrgSessionActor:
    token: str | None
    source: str


@dataclass(frozen=True)
class OrgCredentialActor:
    credential_id: UUID
    workspace_id: UUID
    scopes: frozenset[str] | tuple[str, ...]
    source: str


@dataclass(frozen=True)
class OrgSnapshot:
    body: dict[str, Any]
    etag: str
    replayed: bool = False


@dataclass(frozen=True)
class OrgPage:
    results: list[dict[str, Any]]
    next_cursor: str | None
    previous_cursor: str | None


def _utc_iso(value: datetime) -> str:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _monotonic(now: datetime, current: datetime) -> datetime:
    return max(now, current + timedelta(microseconds=1))


def branch_body(branch: Branch) -> dict[str, Any]:
    return {
        "id": str(branch.pk),
        "workspace_id": str(branch.workspace_id),
        "name": branch.name,
        "code": branch.code,
        "status": branch.status,
        "version": branch.version,
        "created_at": _utc_iso(branch.created_at),
        "updated_at": _utc_iso(branch.updated_at),
    }


def department_body(dept: Department) -> dict[str, Any]:
    return {
        "id": str(dept.pk),
        "workspace_id": str(dept.workspace_id),
        "branch_id": str(dept.branch_id),
        "name": dept.name,
        "code": dept.code,
        "status": dept.status,
        "version": dept.version,
        "created_at": _utc_iso(dept.created_at),
        "updated_at": _utc_iso(dept.updated_at),
    }


def _paginate_org(queryset, *, codec: SignedCursorCodec, scope_id: UUID, limit: int, cursor):
    direction = "next"
    if cursor is not None:
        try:
            direction, cursor_ts, cursor_id = codec.decode(cursor, scope_id)
        except ValueError as error:
            raise OrgValidation([("cursor", "invalid")]) from error
        if direction == "next":
            queryset = queryset.filter(
                Q(created_at__gt=cursor_ts) | Q(created_at=cursor_ts, pk__gt=cursor_id)
            ).order_by("created_at", "pk")
        else:
            queryset = queryset.filter(
                Q(created_at__lt=cursor_ts) | Q(created_at=cursor_ts, pk__lt=cursor_id)
            ).order_by("-created_at", "-pk")
    else:
        queryset = queryset.order_by("created_at", "pk")

    rows = list(queryset[: limit + 1])
    has_more = len(rows) > limit
    rows = rows[:limit]
    if direction == "prev":
        rows.reverse()

    next_cursor = None
    prev_cursor = None
    if rows:
        if direction == "next":
            if has_more:
                last = rows[-1]
                next_cursor = codec.encode(scope_id, "next", last.created_at, last.pk)
            if cursor is not None:
                first = rows[0]
                prev_cursor = codec.encode(scope_id, "prev", first.created_at, first.pk)
        else:
            last = rows[-1]
            next_cursor = codec.encode(scope_id, "next", last.created_at, last.pk)
            if has_more:
                first = rows[0]
                prev_cursor = codec.encode(scope_id, "prev", first.created_at, first.pk)
    return rows, next_cursor, prev_cursor


_BRANCHES_CODEC = SignedCursorCodec(salt="workspaces.branches.cursor.v1")
_DEPARTMENTS_CODEC = SignedCursorCodec(salt="workspaces.departments.cursor.v1")
_CRED_SCOPE_READ = "branches:read"
_CRED_SCOPE_WRITE = "branches:write"


class OrganizationService:
    def __init__(
        self,
        *,
        current_account_id,
        locked_account_id,
        admission,
        locks,
        clock=None,
    ):
        self.current_account_id = current_account_id
        self.locked_account_id = locked_account_id
        self.admission = admission
        self.locks = locks
        self.clock = clock or timezone.now

    def _admit(self, bucket: str, *, account_id: UUID, workspace_id: UUID, source: str) -> None:
        decision = self.admission.admit(
            bucket, account_id=account_id, workspace_id=workspace_id, source=source
        )
        if not decision.allowed:
            raise RateLimited(decision.retry_after)

    def _authorize_read(self, actor, workspace_id: UUID, permission: str):
        if isinstance(actor, OrgCredentialActor):
            if _CRED_SCOPE_READ not in actor.scopes:
                raise OrgPermissionDenied
            if actor.workspace_id != workspace_id:
                raise OrgNotFound
            self._admit(
                "read",
                account_id=actor.credential_id,
                workspace_id=workspace_id,
                source=actor.source,
            )
            return WORKSPACE_WIDE_SCOPE
        account_id = self.current_account_id(actor.token)
        scope = resolve_membership_scope(account_id, workspace_id, permission)
        if scope is None:
            raise OrgNotFound
        self._admit("read", account_id=account_id, workspace_id=workspace_id, source=actor.source)
        return scope

    def _authorize_write_precheck(self, actor, workspace_id: UUID, permission: str):
        if isinstance(actor, OrgCredentialActor):
            if _CRED_SCOPE_WRITE not in actor.scopes:
                raise OrgPermissionDenied
            if actor.workspace_id != workspace_id:
                raise OrgNotFound
            self._admit(
                "write",
                account_id=actor.credential_id,
                workspace_id=workspace_id,
                source=actor.source,
            )
            return ("api_credential", actor.credential_id)
        account_id = self.current_account_id(actor.token)
        if not memberships_granting(account_id, workspace_id, permission).exists():
            raise OrgNotFound
        self._admit("write", account_id=account_id, workspace_id=workspace_id, source=actor.source)
        return ("member", account_id)

    def _lock_workspace_and_actor(
        self, actor, caller_id: UUID, workspace_id: UUID, permission: str
    ):
        self.locks.set_timeout()
        if isinstance(actor, OrgCredentialActor):
            workspace = Workspace.objects.select_for_update().filter(pk=workspace_id).first()
            if workspace is None:
                raise OrgNotFound
            return workspace, "api_credential", actor.credential_id
        if self.locked_account_id(actor.token) != caller_id:
            raise AuthenticationRequired
        workspace = (
            Workspace.objects.select_for_update()
            .filter(pk=workspace_id, owner_id=caller_id)
            .first()
        )
        if workspace is None:
            raise OrgNotFound
        member = (
            memberships_granting(caller_id, workspace_id, permission)
            .select_for_update(of=("self",))
            .first()
        )
        if member is None:
            raise OrgNotFound
        return workspace, "member", member.pk

    def list_branches(
        self,
        actor,
        workspace_id: UUID,
        *,
        status: str | None = None,
        limit: int = 25,
        cursor: str | None = None,
    ) -> OrgPage:
        try:
            try:
                status_filter = validate_org_status_filter(status)
            except ValueError as error:
                raise OrgValidation([("status", "invalid")]) from error
            scope = self._authorize_read(actor, workspace_id, READ_BRANCHES)
            queryset = Branch.objects.filter(workspace_id=workspace_id)
            if not scope.is_workspace_wide:
                queryset = queryset.filter(pk=scope.branch_id)
            if status_filter is not None:
                queryset = queryset.filter(status=status_filter)
            rows, next_cursor, prev_cursor = _paginate_org(
                queryset, codec=_BRANCHES_CODEC, scope_id=workspace_id, limit=limit, cursor=cursor
            )
            return OrgPage([branch_body(r) for r in rows], next_cursor, prev_cursor)
        except (OrgNotFound, OrgPermissionDenied, OrgValidation, RateLimited):
            raise
        except DatabaseError as error:
            raise database_failure(error) from error
        except DependencyUnavailable as error:
            raise Unavailable from error

    def get_branch(self, actor, workspace_id: UUID, branch_id: UUID) -> OrgSnapshot:
        try:
            scope = self._authorize_read(actor, workspace_id, READ_BRANCHES)
            if not scope_allows_branch(scope, branch_id):
                raise OrgNotFound
            branch = Branch.objects.filter(pk=branch_id, workspace_id=workspace_id).first()
            if branch is None:
                raise OrgNotFound
            return OrgSnapshot(branch_body(branch), format_org_etag(branch.version))
        except (OrgNotFound, OrgPermissionDenied, RateLimited):
            raise
        except DatabaseError as error:
            raise database_failure(error) from error
        except DependencyUnavailable as error:
            raise Unavailable from error

    def create_branch(
        self,
        actor,
        workspace_id: UUID,
        *,
        name: Any,
        code: Any,
        idempotency_key: str | None,
        request_id: UUID | None = None,
    ) -> OrgSnapshot:
        try:
            caller_type, caller_id = self._authorize_write_precheck(
                actor, workspace_id, WRITE_BRANCHES
            )
            errors = []
            try:
                clean_name = validate_org_name(name)
            except ValueError:
                errors.append(("name", "invalid"))
                clean_name = {}
            try:
                clean_code = validate_org_code(code)
            except ValueError:
                errors.append(("code", "invalid"))
                clean_code = ""
            if errors:
                raise OrgValidation(errors)

            scope = IdempotencyScope(
                workspace_id=workspace_id,
                caller_type=caller_type,
                caller_id=caller_id,
                operation="workspaces.branches.create",
                method="POST",
                route="/v1/branches",
            )
            payload = {"name": clean_name, "code": clean_code}

            def _apply():
                workspace, actor_type, actor_id = self._lock_workspace_and_actor(
                    actor, caller_id, workspace_id, WRITE_BRANCHES
                )
                now = self.clock()
                try:
                    branch = Branch.objects.create(
                        workspace=workspace,
                        name=clean_name,
                        code=clean_code,
                        status="active",
                        version=1,
                        created_at=now,
                        updated_at=now,
                    )
                except IntegrityError as error:
                    raise OrgConflict from error
                record_org_audit(
                    workspace.pk,
                    actor_id,
                    action=BRANCH_CREATED,
                    occurred_at=now,
                    metadata={
                        "branch_id": str(branch.pk),
                        "code": branch.code,
                        "status": branch.status,
                        "actor_type": actor_type,
                    },
                    request_id=request_id,
                )
                record_branch_event(
                    workspace_id=workspace.pk,
                    event_type=BRANCH_CREATED,
                    branch_id=branch.pk,
                    code=branch.code,
                    status=branch.status,
                    version=branch.version,
                    updated_at=branch.updated_at,
                    request_id=request_id,
                    actor_type=actor_type,
                    actor_id=actor_id,
                )
                return 201, {"body": branch_body(branch), "etag": format_org_etag(branch.version)}

            outcome = IdempotencyService(clock=self.clock).run_atomic(
                scope, idempotency_key, payload, _apply
            )
            return OrgSnapshot(outcome.body["body"], outcome.body["etag"], outcome.replayed)
        except (
            AuthenticationRequired,
            IdempotencyInProgress,
            IdempotencyKeyInvalid,
            IdempotencyKeyReused,
            OrgConflict,
            OrgNotFound,
            OrgPermissionDenied,
            OrgValidation,
            RateLimited,
        ):
            raise
        except (OperationalError, InterfaceError, DatabaseError) as error:
            raise database_failure(error) from error
        except DependencyUnavailable as error:
            raise Unavailable from error

    def update_branch(
        self,
        actor,
        workspace_id: UUID,
        branch_id: UUID,
        *,
        values: dict[str, Any],
        expected_etag: str | None,
        idempotency_key: str | None = None,
        request_id: UUID | None = None,
    ) -> OrgSnapshot:
        try:
            caller_type, caller_id = self._authorize_write_precheck(
                actor, workspace_id, WRITE_BRANCHES
            )
            if not expected_etag:
                raise OrgPreconditionRequired
            try:
                expected_version = parse_org_etag(expected_etag)
            except ValueError as error:
                raise StaleSettings from error
            if not values or set(values) - {"name", "code"}:
                raise OrgValidation([("body", "invalid")])
            patch: dict[str, Any] = {}
            errors = []
            if "name" in values:
                try:
                    patch["name"] = validate_org_name(values["name"])
                except ValueError:
                    errors.append(("name", "invalid"))
            if "code" in values:
                try:
                    patch["code"] = validate_org_code(values["code"])
                except ValueError:
                    errors.append(("code", "invalid"))
            if errors:
                raise OrgValidation(errors)

            def _apply():
                workspace, actor_type, actor_id = self._lock_workspace_and_actor(
                    actor, caller_id, workspace_id, WRITE_BRANCHES
                )
                branch = (
                    Branch.objects.select_for_update()
                    .filter(pk=branch_id, workspace_id=workspace.pk)
                    .first()
                )
                if branch is None:
                    raise OrgNotFound
                if branch.version != expected_version:
                    raise StaleSettings
                if branch.status != "active":
                    raise InvalidOrgTransition
                changes = {k: v for k, v in patch.items() if getattr(branch, k) != v}
                if changes:
                    for key, val in changes.items():
                        setattr(branch, key, val)
                    branch.version += 1
                    branch.updated_at = _monotonic(self.clock(), branch.updated_at)
                    try:
                        branch.save(update_fields=[*changes, "version", "updated_at"])
                    except IntegrityError as error:
                        raise OrgConflict from error
                    record_org_audit(
                        workspace.pk,
                        actor_id,
                        action=BRANCH_UPDATED,
                        occurred_at=branch.updated_at,
                        metadata={
                            "branch_id": str(branch.pk),
                            "code": branch.code,
                            "status": branch.status,
                            "actor_type": actor_type,
                        },
                        request_id=request_id,
                    )
                    record_branch_event(
                        workspace_id=workspace.pk,
                        event_type=BRANCH_UPDATED,
                        branch_id=branch.pk,
                        code=branch.code,
                        status=branch.status,
                        version=branch.version,
                        updated_at=branch.updated_at,
                        request_id=request_id,
                        actor_type=actor_type,
                        actor_id=actor_id,
                    )
                return 200, {"body": branch_body(branch), "etag": format_org_etag(branch.version)}

            if idempotency_key is None:
                from django.db import transaction

                with transaction.atomic(durable=True):
                    _, data = _apply()
                return OrgSnapshot(data["body"], data["etag"], False)

            scope = IdempotencyScope(
                workspace_id=workspace_id,
                caller_type=caller_type,
                caller_id=caller_id,
                operation="workspaces.branches.update",
                method="PATCH",
                route=f"/v1/branches/{branch_id}",
            )
            outcome = IdempotencyService(clock=self.clock).run_atomic(
                scope,
                idempotency_key,
                {"branch_id": str(branch_id), "values": patch, "if_match": expected_etag},
                _apply,
            )
            return OrgSnapshot(outcome.body["body"], outcome.body["etag"], outcome.replayed)
        except (
            AuthenticationRequired,
            IdempotencyInProgress,
            IdempotencyKeyInvalid,
            IdempotencyKeyReused,
            InvalidOrgTransition,
            OrgConflict,
            OrgNotFound,
            OrgPermissionDenied,
            OrgPreconditionRequired,
            OrgValidation,
            RateLimited,
            StaleSettings,
        ):
            raise
        except (OperationalError, InterfaceError, DatabaseError) as error:
            raise database_failure(error) from error
        except DependencyUnavailable as error:
            raise Unavailable from error

    def archive_branch(
        self,
        actor,
        workspace_id: UUID,
        branch_id: UUID,
        *,
        idempotency_key: str | None,
        expected_etag: str | None = None,
        request_id: UUID | None = None,
    ) -> OrgSnapshot:
        try:
            caller_type, caller_id = self._authorize_write_precheck(
                actor, workspace_id, WRITE_BRANCHES
            )
            expected_version = None
            if expected_etag is not None:
                try:
                    expected_version = parse_org_etag(expected_etag)
                except ValueError as error:
                    raise StaleSettings from error

            scope = IdempotencyScope(
                workspace_id=workspace_id,
                caller_type=caller_type,
                caller_id=caller_id,
                operation="workspaces.branches.archive",
                method="POST",
                route=f"/v1/branches/{branch_id}/archive",
            )

            def _apply():
                workspace, actor_type, actor_id = self._lock_workspace_and_actor(
                    actor, caller_id, workspace_id, WRITE_BRANCHES
                )
                branch = (
                    Branch.objects.select_for_update()
                    .filter(pk=branch_id, workspace_id=workspace.pk)
                    .first()
                )
                if branch is None:
                    raise OrgNotFound
                if expected_version is not None and branch.version != expected_version:
                    raise StaleSettings
                if branch.status != "active":
                    raise InvalidOrgTransition
                if Department.objects.filter(
                    workspace_id=workspace.pk, branch_id=branch.pk, status="active"
                ).exists():
                    raise OrgConflict
                branch.status = "archived"
                branch.version += 1
                branch.updated_at = _monotonic(self.clock(), branch.updated_at)
                branch.save(update_fields=["status", "version", "updated_at"])
                record_org_audit(
                    workspace.pk,
                    actor_id,
                    action=BRANCH_ARCHIVED,
                    occurred_at=branch.updated_at,
                    metadata={
                        "branch_id": str(branch.pk),
                        "code": branch.code,
                        "status": branch.status,
                        "actor_type": actor_type,
                    },
                    request_id=request_id,
                )
                record_branch_event(
                    workspace_id=workspace.pk,
                    event_type=BRANCH_ARCHIVED,
                    branch_id=branch.pk,
                    code=branch.code,
                    status=branch.status,
                    version=branch.version,
                    updated_at=branch.updated_at,
                    request_id=request_id,
                    actor_type=actor_type,
                    actor_id=actor_id,
                )
                return 200, {"body": branch_body(branch), "etag": format_org_etag(branch.version)}

            outcome = IdempotencyService(clock=self.clock).run_atomic(
                scope,
                idempotency_key,
                {"branch_id": str(branch_id), "if_match": expected_etag},
                _apply,
            )
            return OrgSnapshot(outcome.body["body"], outcome.body["etag"], outcome.replayed)
        except (
            AuthenticationRequired,
            IdempotencyInProgress,
            IdempotencyKeyInvalid,
            IdempotencyKeyReused,
            InvalidOrgTransition,
            OrgConflict,
            OrgNotFound,
            OrgPermissionDenied,
            RateLimited,
            StaleSettings,
        ):
            raise
        except (OperationalError, InterfaceError, DatabaseError) as error:
            raise database_failure(error) from error
        except DependencyUnavailable as error:
            raise Unavailable from error

    def list_departments(
        self,
        actor,
        workspace_id: UUID,
        *,
        branch_id: UUID | None = None,
        status: str | None = None,
        limit: int = 25,
        cursor: str | None = None,
    ) -> OrgPage:
        try:
            try:
                status_filter = validate_org_status_filter(status)
            except ValueError as error:
                raise OrgValidation([("status", "invalid")]) from error
            scope = self._authorize_read(actor, workspace_id, READ_DEPARTMENTS)
            queryset = Department.objects.filter(workspace_id=workspace_id)
            if not scope.is_workspace_wide:
                queryset = queryset.filter(branch_id=scope.branch_id)
                if scope.department_id is not None:
                    queryset = queryset.filter(pk=scope.department_id)
            if branch_id is not None:
                queryset = queryset.filter(branch_id=branch_id)
            if status_filter is not None:
                queryset = queryset.filter(status=status_filter)
            rows, next_cursor, prev_cursor = _paginate_org(
                queryset,
                codec=_DEPARTMENTS_CODEC,
                scope_id=workspace_id,
                limit=limit,
                cursor=cursor,
            )
            return OrgPage([department_body(r) for r in rows], next_cursor, prev_cursor)
        except (OrgNotFound, OrgPermissionDenied, OrgValidation, RateLimited):
            raise
        except DatabaseError as error:
            raise database_failure(error) from error
        except DependencyUnavailable as error:
            raise Unavailable from error

    def get_department(self, actor, workspace_id: UUID, department_id: UUID) -> OrgSnapshot:
        try:
            scope = self._authorize_read(actor, workspace_id, READ_DEPARTMENTS)
            dept = Department.objects.filter(pk=department_id, workspace_id=workspace_id).first()
            if dept is None or not scope_allows_department(
                scope, branch_id=dept.branch_id, department_id=dept.pk
            ):
                raise OrgNotFound
            return OrgSnapshot(department_body(dept), format_org_etag(dept.version))
        except (OrgNotFound, OrgPermissionDenied, RateLimited):
            raise
        except DatabaseError as error:
            raise database_failure(error) from error
        except DependencyUnavailable as error:
            raise Unavailable from error

    def create_department(
        self,
        actor,
        workspace_id: UUID,
        *,
        branch_id: Any,
        name: Any,
        code: Any,
        idempotency_key: str | None,
        request_id: UUID | None = None,
    ) -> OrgSnapshot:
        try:
            caller_type, caller_id = self._authorize_write_precheck(
                actor, workspace_id, WRITE_DEPARTMENTS
            )
            errors = []
            try:
                clean_branch_id = UUID(str(branch_id))
                if str(clean_branch_id) != str(branch_id):
                    raise ValueError
            except (ValueError, TypeError):
                errors.append(("branch_id", "invalid"))
                clean_branch_id = None
            try:
                clean_name = validate_org_name(name)
            except ValueError:
                errors.append(("name", "invalid"))
                clean_name = {}
            try:
                clean_code = validate_org_code(code)
            except ValueError:
                errors.append(("code", "invalid"))
                clean_code = ""
            if errors:
                raise OrgValidation(errors)

            scope = IdempotencyScope(
                workspace_id=workspace_id,
                caller_type=caller_type,
                caller_id=caller_id,
                operation="workspaces.departments.create",
                method="POST",
                route="/v1/departments",
            )
            payload = {
                "branch_id": str(clean_branch_id),
                "name": clean_name,
                "code": clean_code,
            }

            def _apply():
                workspace, actor_type, actor_id = self._lock_workspace_and_actor(
                    actor, caller_id, workspace_id, WRITE_DEPARTMENTS
                )
                branch = (
                    Branch.objects.select_for_update()
                    .filter(pk=clean_branch_id, workspace_id=workspace.pk, status="active")
                    .first()
                )
                if branch is None:
                    raise OrgValidation([("branch_id", "invalid")])
                now = self.clock()
                try:
                    dept = Department.objects.create(
                        workspace=workspace,
                        branch=branch,
                        name=clean_name,
                        code=clean_code,
                        status="active",
                        version=1,
                        created_at=now,
                        updated_at=now,
                    )
                except IntegrityError as error:
                    raise OrgConflict from error
                record_org_audit(
                    workspace.pk,
                    actor_id,
                    action=DEPARTMENT_CREATED,
                    occurred_at=now,
                    metadata={
                        "department_id": str(dept.pk),
                        "branch_id": str(branch.pk),
                        "code": dept.code,
                        "status": dept.status,
                        "actor_type": actor_type,
                    },
                    request_id=request_id,
                )
                record_department_event(
                    workspace_id=workspace.pk,
                    event_type=DEPARTMENT_CREATED,
                    department_id=dept.pk,
                    branch_id=branch.pk,
                    code=dept.code,
                    status=dept.status,
                    version=dept.version,
                    updated_at=dept.updated_at,
                    request_id=request_id,
                    actor_type=actor_type,
                    actor_id=actor_id,
                )
                return 201, {"body": department_body(dept), "etag": format_org_etag(dept.version)}

            outcome = IdempotencyService(clock=self.clock).run_atomic(
                scope, idempotency_key, payload, _apply
            )
            return OrgSnapshot(outcome.body["body"], outcome.body["etag"], outcome.replayed)
        except (
            AuthenticationRequired,
            IdempotencyInProgress,
            IdempotencyKeyInvalid,
            IdempotencyKeyReused,
            OrgConflict,
            OrgNotFound,
            OrgPermissionDenied,
            OrgValidation,
            RateLimited,
        ):
            raise
        except (OperationalError, InterfaceError, DatabaseError) as error:
            raise database_failure(error) from error
        except DependencyUnavailable as error:
            raise Unavailable from error

    def update_department(
        self,
        actor,
        workspace_id: UUID,
        department_id: UUID,
        *,
        values: dict[str, Any],
        expected_etag: str | None,
        idempotency_key: str | None = None,
        request_id: UUID | None = None,
    ) -> OrgSnapshot:
        try:
            caller_type, caller_id = self._authorize_write_precheck(
                actor, workspace_id, WRITE_DEPARTMENTS
            )
            if not expected_etag:
                raise OrgPreconditionRequired
            try:
                expected_version = parse_org_etag(expected_etag)
            except ValueError as error:
                raise StaleSettings from error
            if not values or set(values) - {"name", "code"}:
                raise OrgValidation([("body", "invalid")])
            patch: dict[str, Any] = {}
            errors = []
            if "name" in values:
                try:
                    patch["name"] = validate_org_name(values["name"])
                except ValueError:
                    errors.append(("name", "invalid"))
            if "code" in values:
                try:
                    patch["code"] = validate_org_code(values["code"])
                except ValueError:
                    errors.append(("code", "invalid"))
            if errors:
                raise OrgValidation(errors)

            def _apply():
                workspace, actor_type, actor_id = self._lock_workspace_and_actor(
                    actor, caller_id, workspace_id, WRITE_DEPARTMENTS
                )
                dept = (
                    Department.objects.select_for_update()
                    .filter(pk=department_id, workspace_id=workspace.pk)
                    .first()
                )
                if dept is None:
                    raise OrgNotFound
                if dept.version != expected_version:
                    raise StaleSettings
                if dept.status != "active":
                    raise InvalidOrgTransition
                changes = {k: v for k, v in patch.items() if getattr(dept, k) != v}
                if changes:
                    for key, val in changes.items():
                        setattr(dept, key, val)
                    dept.version += 1
                    dept.updated_at = _monotonic(self.clock(), dept.updated_at)
                    try:
                        dept.save(update_fields=[*changes, "version", "updated_at"])
                    except IntegrityError as error:
                        raise OrgConflict from error
                    record_org_audit(
                        workspace.pk,
                        actor_id,
                        action=DEPARTMENT_UPDATED,
                        occurred_at=dept.updated_at,
                        metadata={
                            "department_id": str(dept.pk),
                            "branch_id": str(dept.branch_id),
                            "code": dept.code,
                            "status": dept.status,
                            "actor_type": actor_type,
                        },
                        request_id=request_id,
                    )
                    record_department_event(
                        workspace_id=workspace.pk,
                        event_type=DEPARTMENT_UPDATED,
                        department_id=dept.pk,
                        branch_id=dept.branch_id,
                        code=dept.code,
                        status=dept.status,
                        version=dept.version,
                        updated_at=dept.updated_at,
                        request_id=request_id,
                        actor_type=actor_type,
                        actor_id=actor_id,
                    )
                return 200, {"body": department_body(dept), "etag": format_org_etag(dept.version)}

            if idempotency_key is None:
                from django.db import transaction

                with transaction.atomic(durable=True):
                    _, data = _apply()
                return OrgSnapshot(data["body"], data["etag"], False)

            scope = IdempotencyScope(
                workspace_id=workspace_id,
                caller_type=caller_type,
                caller_id=caller_id,
                operation="workspaces.departments.update",
                method="PATCH",
                route=f"/v1/departments/{department_id}",
            )
            outcome = IdempotencyService(clock=self.clock).run_atomic(
                scope,
                idempotency_key,
                {"department_id": str(department_id), "values": patch, "if_match": expected_etag},
                _apply,
            )
            return OrgSnapshot(outcome.body["body"], outcome.body["etag"], outcome.replayed)
        except (
            AuthenticationRequired,
            IdempotencyInProgress,
            IdempotencyKeyInvalid,
            IdempotencyKeyReused,
            InvalidOrgTransition,
            OrgConflict,
            OrgNotFound,
            OrgPermissionDenied,
            OrgPreconditionRequired,
            OrgValidation,
            RateLimited,
            StaleSettings,
        ):
            raise
        except (OperationalError, InterfaceError, DatabaseError) as error:
            raise database_failure(error) from error
        except DependencyUnavailable as error:
            raise Unavailable from error

    def archive_department(
        self,
        actor,
        workspace_id: UUID,
        department_id: UUID,
        *,
        idempotency_key: str | None,
        expected_etag: str | None = None,
        request_id: UUID | None = None,
    ) -> OrgSnapshot:
        try:
            caller_type, caller_id = self._authorize_write_precheck(
                actor, workspace_id, WRITE_DEPARTMENTS
            )
            expected_version = None
            if expected_etag is not None:
                try:
                    expected_version = parse_org_etag(expected_etag)
                except ValueError as error:
                    raise StaleSettings from error

            scope = IdempotencyScope(
                workspace_id=workspace_id,
                caller_type=caller_type,
                caller_id=caller_id,
                operation="workspaces.departments.archive",
                method="POST",
                route=f"/v1/departments/{department_id}/archive",
            )

            def _apply():
                workspace, actor_type, actor_id = self._lock_workspace_and_actor(
                    actor, caller_id, workspace_id, WRITE_DEPARTMENTS
                )
                dept = (
                    Department.objects.select_for_update()
                    .filter(pk=department_id, workspace_id=workspace.pk)
                    .first()
                )
                if dept is None:
                    raise OrgNotFound
                if expected_version is not None and dept.version != expected_version:
                    raise StaleSettings
                if dept.status != "active":
                    raise InvalidOrgTransition
                dept.status = "archived"
                dept.version += 1
                dept.updated_at = _monotonic(self.clock(), dept.updated_at)
                dept.save(update_fields=["status", "version", "updated_at"])
                record_org_audit(
                    workspace.pk,
                    actor_id,
                    action=DEPARTMENT_ARCHIVED,
                    occurred_at=dept.updated_at,
                    metadata={
                        "department_id": str(dept.pk),
                        "branch_id": str(dept.branch_id),
                        "code": dept.code,
                        "status": dept.status,
                        "actor_type": actor_type,
                    },
                    request_id=request_id,
                )
                record_department_event(
                    workspace_id=workspace.pk,
                    event_type=DEPARTMENT_ARCHIVED,
                    department_id=dept.pk,
                    branch_id=dept.branch_id,
                    code=dept.code,
                    status=dept.status,
                    version=dept.version,
                    updated_at=dept.updated_at,
                    request_id=request_id,
                    actor_type=actor_type,
                    actor_id=actor_id,
                )
                return 200, {"body": department_body(dept), "etag": format_org_etag(dept.version)}

            outcome = IdempotencyService(clock=self.clock).run_atomic(
                scope,
                idempotency_key,
                {"department_id": str(department_id), "if_match": expected_etag},
                _apply,
            )
            return OrgSnapshot(outcome.body["body"], outcome.body["etag"], outcome.replayed)
        except (
            AuthenticationRequired,
            IdempotencyInProgress,
            IdempotencyKeyInvalid,
            IdempotencyKeyReused,
            InvalidOrgTransition,
            OrgNotFound,
            OrgPermissionDenied,
            RateLimited,
            StaleSettings,
        ):
            raise
        except (OperationalError, InterfaceError, DatabaseError) as error:
            raise database_failure(error) from error
        except DependencyUnavailable as error:
            raise Unavailable from error
