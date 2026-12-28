from datetime import UTC, timedelta
from hashlib import sha256
from uuid import UUID

from django.db import DatabaseError, InterfaceError, OperationalError, transaction
from django.db.models import Q
from django.utils import timezone

from apps.crm.application.ports import (
    LeadCredentialActor,
    LeadEntitlementRequired,
    LeadNotFound,
    LeadPage,
    LeadPermissionDenied,
    LeadPreconditionRequired,
    LeadSessionActor,
    LeadSnapshot,
    LeadValidation,
    RateLimited,
    StaleLead,
    Unavailable,
)
from apps.crm.domain.leads import format_etag, parse_etag, validate_create, validate_patch
from apps.crm.models import Lead
from apps.identity.application.ports import DependencyUnavailable
from apps.integrations.application.events import record_event
from apps.integrations.application.idempotency import (
    IdempotencyKeyInvalid,
    IdempotencyScope,
)
from apps.workspaces.application.audit import (
    LEAD_CREATED,
    LEAD_UPDATED,
    record_lead_audit,
)
from apps.workspaces.application.crm_assignees import (
    CrmAssigneeValidation,
    list_crm_assignees,
    validate_crm_assignee,
)
from apps.workspaces.application.permissions import (
    scope_allows_target,
    validate_active_org_scope,
)
from apps.workspaces.application.ports import Unavailable as WorkspaceUnavailable
from modora.api.pagination import SignedCursorCodec

_CURSOR = SignedCursorCodec("crm.leads.cursor")


def _utc_iso(value):
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _monotonic(now, previous):
    return max(now, previous + timedelta(microseconds=1))


def lead_body(row):
    return {
        "id": str(row.pk),
        "workspace_id": str(row.workspace_id),
        "branch_id": str(row.branch_id) if row.branch_id is not None else None,
        "department_id": str(row.department_id) if row.department_id is not None else None,
        "full_name": row.full_name,
        "email": row.email,
        "phone": row.phone,
        "source": row.source,
        "notes": row.notes,
        "assignee_membership_id": (
            str(row.assignee_membership_id) if row.assignee_membership_id is not None else None
        ),
        "version": row.version,
        "created_at": _utc_iso(row.created_at),
        "updated_at": _utc_iso(row.updated_at),
    }


def lead_snapshot(row):
    return LeadSnapshot(lead_body(row), format_etag(row.version))


def _receipt(row):
    body = lead_body(row)
    return {
        "id": body["id"],
        "workspace_id": body["workspace_id"],
        "version": body["version"],
        "created_at": body["created_at"],
        "updated_at": body["updated_at"],
    }


def _scope_key(workspace_id, actor_type, actor_id, scope, filters):
    raw = ":".join(
        (
            str(workspace_id),
            actor_type,
            str(actor_id),
            str(scope.branch_id),
            str(scope.department_id),
            repr(sorted(filters.items())),
        )
    )
    return sha256(raw.encode()).hexdigest()


def _visible_queryset(workspace_id, scope):
    query = Lead.objects.filter(workspace_id=workspace_id)
    if not scope.is_workspace_wide:
        if scope.branch_id is None:
            return query.none()
        query = query.filter(branch_id=scope.branch_id)
        if scope.department_id is not None:
            query = query.filter(department_id=scope.department_id)
    return query


def _paginate(query, *, scope_key, limit, cursor):
    if cursor is not None:
        try:
            direction, cursor_ts, cursor_id = _CURSOR.decode(cursor, scope_key)
        except ValueError as error:
            raise LeadValidation([("cursor", "invalid")]) from error
        if direction != "next":
            raise LeadValidation([("cursor", "invalid")])
        query = query.filter(
            Q(created_at__lt=cursor_ts) | Q(created_at=cursor_ts, pk__lt=cursor_id)
        )
    query = query.order_by("-created_at", "-pk")
    selected = list(query[: limit + 1])
    more = len(selected) > limit
    rows = selected[:limit]
    next_cursor = None
    if rows and more:
        boundary = rows[-1]
        next_cursor = _CURSOR.encode(scope_key, "next", boundary.created_at, boundary.pk)
    return rows, next_cursor, None


class LeadService:
    def __init__(self, authority, admission, idempotency, *, clock=None):
        self.authority = authority
        self.admission = admission
        self.idempotency = idempotency
        self.clock = clock or timezone.now

    @staticmethod
    def _actor_type(actor):
        return "api_credential" if isinstance(actor, LeadCredentialActor) else "member"

    def _authorize(self, actor, workspace_id, *, write, lock=False):
        return self.authority.authorize(actor, workspace_id, write=write, lock=lock)

    def _admit(self, context, workspace_id, source, *, write):
        decision = self.admission.admit(
            "write" if write else "read",
            context.actor_type,
            context.actor_id,
            workspace_id,
            source,
        )
        if not decision.allowed:
            raise RateLimited(decision.retry_after)

    @staticmethod
    def _validate_lead_scope(workspace_id, scope, branch_id, department_id):
        if not scope_allows_target(
            scope, branch_id=branch_id, department_id=department_id
        ) or not validate_active_org_scope(workspace_id, branch_id, department_id):
            raise LeadValidation([("branch_id", "invalid")])

    def create(self, actor, workspace_id, data, *, idempotency_key, request_id):
        try:
            pre_context = self._authorize(actor, workspace_id, write=True)
            self._admit(pre_context, workspace_id, actor.source, write=True)

            scope = IdempotencyScope(
                workspace_id=workspace_id,
                caller_type=pre_context.actor_type,
                caller_id=pre_context.actor_id,
                operation="crm.leads.create",
                method="POST",
                route="/v1/leads",
            )

            def apply_create():
                try:
                    values = validate_create(data, actor_scope=context.scope)
                except ValueError as error:
                    raise LeadValidation([(str(error), "invalid")]) from error
                self._validate_lead_scope(
                    workspace_id, context.scope, values["branch_id"], values["department_id"]
                )
                if values["assignee_membership_id"] is not None and not validate_crm_assignee(
                    workspace_id,
                    values["assignee_membership_id"],
                    actor_scope=context.scope,
                    branch_id=values["branch_id"],
                    department_id=values["department_id"],
                ):
                    raise LeadValidation([("assignee_membership_id", "invalid")])
                now = self.clock()
                row = Lead.objects.create(
                    workspace_id=workspace_id,
                    branch_id=values["branch_id"],
                    department_id=values["department_id"],
                    full_name=values["full_name"],
                    email=values["email"],
                    phone=values["phone"],
                    source=values["source"],
                    notes=values["notes"],
                    assignee_membership_id=values["assignee_membership_id"],
                    version=1,
                    created_at=now,
                    updated_at=now,
                )
                metadata = {
                    "lead_id": str(row.pk),
                    "actor_type": context.actor_type,
                    "version": row.version,
                    "changed_fields": [],
                }
                record_event(
                    workspace_id=workspace_id,
                    event_type=LEAD_CREATED,
                    occurred_at=now,
                    request_id=request_id,
                    actor_type=context.actor_type,
                    actor_id=context.actor_id,
                    data={
                        "object": "lead",
                        "id": str(row.pk),
                        "version": row.version,
                        "changed_fields": [],
                    },
                )
                record_lead_audit(
                    workspace_id,
                    context.actor_id,
                    action=LEAD_CREATED,
                    occurred_at=now,
                    metadata=metadata,
                    request_id=request_id,
                )
                return 201, _receipt(row)

            with transaction.atomic():
                # Lock current authority before idempotency lookup so changed-body
                # and in-progress retries cannot reveal key state after revocation.
                context = self._authorize(actor, workspace_id, write=True, lock=True)
                outcome = self.idempotency.run_atomic(scope, idempotency_key, data, apply_create)
                try:
                    lead_id = UUID(outcome.body["id"])
                except (ValueError, TypeError, KeyError) as error:
                    raise LeadNotFound from error
                if not _visible_queryset(workspace_id, context.scope).filter(pk=lead_id).exists():
                    raise LeadNotFound
            return LeadSnapshot(
                outcome.body, format_etag(outcome.body["version"])
            ), outcome.replayed
        except (LeadNotFound, LeadPermissionDenied, LeadEntitlementRequired, LeadValidation):
            raise
        except WorkspaceUnavailable as error:
            raise Unavailable(error.retry_after) from error
        except IdempotencyKeyInvalid:
            raise
        except (DatabaseError, InterfaceError, OperationalError, DependencyUnavailable) as error:
            raise Unavailable from error

    def read(self, actor, workspace_id, lead_id):
        try:
            context = self._authorize(actor, workspace_id, write=False)
            self._admit(context, workspace_id, actor.source, write=False)
            row = _visible_queryset(workspace_id, context.scope).filter(pk=lead_id).first()
            if row is None:
                raise LeadNotFound
            return lead_snapshot(row)
        except (LeadNotFound, LeadPermissionDenied, LeadEntitlementRequired):
            raise
        except WorkspaceUnavailable as error:
            raise Unavailable(error.retry_after) from error
        except (DatabaseError, InterfaceError, OperationalError, DependencyUnavailable) as error:
            raise Unavailable from error

    def list(self, actor, workspace_id, *, limit, cursor, filters):
        try:
            context = self._authorize(actor, workspace_id, write=False)
            self._admit(context, workspace_id, actor.source, write=False)
            query = _visible_queryset(workspace_id, context.scope)
            normalized = {}
            if "source" in filters:
                source = filters["source"]
                if not isinstance(source, str) or source not in (
                    "manual",
                    "referral",
                    "website",
                    "social",
                    "phone",
                    "other",
                ):
                    raise LeadValidation([("source", "invalid")])
                normalized["source"] = source
                query = query.filter(source=source)
            if "assignee_membership_id" in filters:
                raw = filters["assignee_membership_id"]
                if raw == "unassigned":
                    query = query.filter(assignee_membership_id__isnull=True)
                    normalized["assignee_membership_id"] = raw
                else:
                    try:
                        value = UUID(raw)
                        if str(value) != raw:
                            raise ValueError
                    except (ValueError, TypeError):
                        raise LeadValidation([("assignee_membership_id", "invalid")]) from None
                    query = query.filter(assignee_membership_id=value)
                    normalized["assignee_membership_id"] = str(value)
            scope_key = _scope_key(
                workspace_id, context.actor_type, context.actor_id, context.scope, normalized
            )
            rows, next_cursor, previous_cursor = _paginate(
                query.order_by("-created_at", "-pk"),
                scope_key=scope_key,
                limit=limit,
                cursor=cursor,
            )
            return LeadPage([lead_body(row) for row in rows], next_cursor, previous_cursor)
        except (LeadValidation, LeadNotFound, LeadPermissionDenied, LeadEntitlementRequired):
            raise
        except WorkspaceUnavailable as error:
            raise Unavailable(error.retry_after) from error
        except (DatabaseError, InterfaceError, OperationalError, DependencyUnavailable) as error:
            raise Unavailable from error

    def update(self, actor, workspace_id, lead_id, data, *, expected_etag, request_id):
        try:
            is_session_actor = isinstance(actor, LeadSessionActor)
            pre_context = self._authorize(actor, workspace_id, write=not is_session_actor)
            self._admit(pre_context, workspace_id, actor.source, write=True)
            with transaction.atomic():
                context = self._authorize(
                    actor, workspace_id, write=not is_session_actor, lock=True
                )
                row = (
                    _visible_queryset(workspace_id, context.scope)
                    .select_for_update()
                    .filter(pk=lead_id)
                    .first()
                )
                if row is None:
                    raise LeadNotFound
                if is_session_actor:
                    context = self._authorize(actor, workspace_id, write=True, lock=True)
                if expected_etag is None:
                    raise LeadPreconditionRequired
                try:
                    expected_version = parse_etag(expected_etag)
                except ValueError as error:
                    raise LeadValidation([("if_match", "invalid")]) from error
                if row.version != expected_version:
                    raise StaleLead
                current = {
                    "full_name": row.full_name,
                    "email": row.email,
                    "phone": row.phone,
                    "source": row.source,
                    "notes": row.notes,
                    "assignee_membership_id": row.assignee_membership_id,
                }
                try:
                    values = validate_patch(data, current)
                except ValueError as error:
                    raise LeadValidation([(str(error), "invalid")]) from error
                changed = sorted(field for field in data if values[field] != current[field])
                if not changed:
                    return lead_snapshot(row)
                new_assignee = values["assignee_membership_id"]
                if (
                    "assignee_membership_id" in changed
                    and new_assignee is not None
                    and not validate_crm_assignee(
                        workspace_id,
                        new_assignee,
                        actor_scope=context.scope,
                        branch_id=row.branch_id,
                        department_id=row.department_id,
                    )
                ):
                    raise LeadValidation([("assignee_membership_id", "invalid")])
                for field in changed:
                    setattr(row, field, values[field])
                row.version += 1
                row.updated_at = _monotonic(self.clock(), row.updated_at)
                row.save(update_fields=[*changed, "version", "updated_at"])
                metadata = {
                    "lead_id": str(row.pk),
                    "actor_type": context.actor_type,
                    "version": row.version,
                    "changed_fields": changed,
                }
                record_event(
                    workspace_id=workspace_id,
                    event_type=LEAD_UPDATED,
                    occurred_at=row.updated_at,
                    request_id=request_id,
                    actor_type=context.actor_type,
                    actor_id=context.actor_id,
                    data={
                        "object": "lead",
                        "id": str(row.pk),
                        "version": row.version,
                        "changed_fields": changed,
                    },
                )
                record_lead_audit(
                    workspace_id,
                    context.actor_id,
                    action=LEAD_UPDATED,
                    occurred_at=row.updated_at,
                    metadata=metadata,
                    request_id=request_id,
                )
                return lead_snapshot(row)
        except (
            LeadNotFound,
            LeadPermissionDenied,
            LeadEntitlementRequired,
            LeadValidation,
            LeadPreconditionRequired,
            StaleLead,
        ):
            raise
        except WorkspaceUnavailable as error:
            raise Unavailable(error.retry_after) from error
        except (DatabaseError, InterfaceError, OperationalError, DependencyUnavailable) as error:
            raise Unavailable from error

    def list_assignees(
        self,
        actor,
        workspace_id,
        *,
        limit,
        cursor,
        branch_id,
        department_id,
        branch_supplied=False,
        department_supplied=False,
        include_all_visible=False,
    ):
        try:
            context = self._authorize(actor, workspace_id, write=True)
            self._admit(context, workspace_id, actor.source, write=False)
            if branch_supplied or department_supplied:
                branch, department = branch_id, department_id
            else:
                branch, department = context.scope.branch_id, context.scope.department_id
            results, next_cursor, previous_cursor = list_crm_assignees(
                workspace_id,
                actor_scope=context.scope,
                branch_id=branch,
                department_id=department,
                limit=limit,
                cursor=cursor,
                include_all_visible=include_all_visible,
            )
            return LeadPage(results, next_cursor, previous_cursor)
        except (LeadNotFound, LeadPermissionDenied, LeadEntitlementRequired, LeadValidation):
            raise
        except CrmAssigneeValidation as error:
            raise LeadValidation(error.errors) from error
        except WorkspaceUnavailable as error:
            raise Unavailable(error.retry_after) from error
        except (DatabaseError, InterfaceError, OperationalError, DependencyUnavailable) as error:
            raise Unavailable from error


__all__ = [
    "LeadService",
    "lead_body",
    "lead_snapshot",
]
