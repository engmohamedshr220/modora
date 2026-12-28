"""Transactional deal follow-up commands and scoped reads."""

from contextlib import contextmanager
from datetime import timedelta
from uuid import UUID

from django.db import InterfaceError, OperationalError, transaction
from django.db.models import Q
from django.utils import timezone

from apps.crm.application.deals import _etag, _scope_key, _scoped, _utc_iso
from apps.crm.application.ports import (
    LeadNotFound,
    LeadPage,
    LeadPreconditionRequired,
    LeadSnapshot,
    LeadValidation,
    RateLimited,
    StaleLead,
    Unavailable,
)
from apps.crm.domain.deals import parse_etag
from apps.crm.domain.follow_ups import (
    LocalTimeError,
    is_overdue,
    normalize_title,
    resolve_due_time,
    transition,
)
from apps.crm.models import Deal, DealActivity, FollowUp
from apps.identity.application.ports import DependencyUnavailable
from apps.integrations.application.events import record_event
from apps.integrations.application.idempotency import IdempotencyScope
from apps.workspaces.application.audit import record_follow_up_audit
from apps.workspaces.application.crm_assignees import (
    CrmAssigneeValidation,
    crm_assignee_is_visible,
    crm_assignee_labels,
    list_crm_assignees,
    validate_crm_assignee,
)
from apps.workspaces.application.permissions import validate_active_org_scope
from apps.workspaces.application.ports import Unavailable as WorkspaceUnavailable
from apps.workspaces.application.settings import workspace_time_zone
from modora.api.pagination import SignedCursorCodec

_CURSOR = SignedCursorCodec("crm.follow_ups.cursor")
_DUE_FIELDS = {"due_local", "time_zone", "utc_offset_minutes"}
_EDIT_FIELDS = {"title", "assignee_membership_id", *_DUE_FIELDS}


class FollowUpError(Exception):
    def __init__(self, code, offsets=()):
        self.code = code
        self.offsets = offsets
        super().__init__(code)


@contextmanager
def _dependencies():
    try:
        yield
    except CrmAssigneeValidation as error:
        raise LeadValidation(error.errors) from error
    except WorkspaceUnavailable as error:
        raise Unavailable(error.retry_after) from error
    except (OperationalError, InterfaceError, DependencyUnavailable) as error:
        raise Unavailable from error


def _edit_fields(data, *, create=False):
    if not isinstance(data, dict) or not data:
        raise LeadValidation([("body", "invalid")])
    fields = data.keys()
    if not create and fields == {"status"}:
        if data["status"] not in ("completed", "cancelled"):
            raise LeadValidation([("status", "invalid")])
        return data
    required = _EDIT_FIELDS - {"utc_offset_minutes"} if create else set()
    if fields & _DUE_FIELDS:
        required |= {"due_local", "time_zone"}
    if not required <= fields or fields - _EDIT_FIELDS:
        raise LeadValidation([("body", "invalid")])

    values = data.copy()
    if "title" in values:
        try:
            values["title"] = normalize_title(values["title"])
        except ValueError as error:
            raise LeadValidation([("title", "invalid")]) from error
    if "assignee_membership_id" in values:
        raw = values["assignee_membership_id"]
        try:
            if str(UUID(raw)) != raw:
                raise ValueError
        except (ValueError, TypeError, AttributeError) as error:
            raise LeadValidation([("assignee_membership_id", "invalid")]) from error
    if "utc_offset_minutes" in values and type(values["utc_offset_minutes"]) is not int:
        raise LeadValidation([("utc_offset_minutes", "invalid")])
    return values


def _due_at(values, zone):
    try:
        return resolve_due_time(
            values["due_local"], values["time_zone"], zone, values.get("utc_offset_minutes")
        )
    except LocalTimeError as error:
        if error.code in ("due_local", "time_zone", "utc_offset_minutes"):
            raise LeadValidation([(error.code, "invalid")]) from error
        raise FollowUpError(error.code, error.offsets) from error


def _target(assignee_id, deal):
    return assignee_id, deal.branch_id, deal.department_id


def _receipt(row, zone, now):
    return {
        "id": str(row.pk),
        "workspace_id": str(row.workspace_id),
        "deal_id": str(row.deal_id),
        "title": row.title,
        "assignee_membership_id": str(row.assignee_membership_id),
        "due_at": _utc_iso(row.due_at),
        "workspace_time_zone": zone,
        "status": row.status,
        "is_overdue": is_overdue(row.status, row.due_at, now),
        "version": row.version,
        "created_at": _utc_iso(row.created_at),
        "updated_at": _utc_iso(row.updated_at),
        "resolved_at": _utc_iso(row.resolved_at) if row.resolved_at else None,
    }


def _represented(receipt, target, labels):
    return {
        **receipt,
        "assignee_label": labels.get(target, "Sales team member"),
        "assignee_available": target in labels,
    }


def _confirmed_assignee(row, context):
    if context.scope.role == "provider" and row.assignee_membership_id != context.actor_id:
        raise FollowUpError("follow_up_not_assigned")


def _cursor_key(workspace_id, context, endpoint, *filters):
    return _scope_key(
        workspace_id,
        context,
        endpoint,
        (context.scope.role, context.scope.is_workspace_wide, *filters),
    )


def _page(query, scope_key, limit, cursor, *, ascending):
    if type(limit) is not int or not 1 <= limit <= 100:
        raise LeadValidation([("limit", "invalid")])
    field = "due_at" if ascending else "updated_at"
    previous = False
    if cursor is not None:
        try:
            direction, timestamp, identifier = _CURSOR.decode(cursor, scope_key)
        except ValueError as error:
            raise LeadValidation([("cursor", "invalid")]) from error
        previous = direction == "previous"
        comparison = "gt" if ascending != previous else "lt"
        query = query.filter(
            Q(**{f"{field}__{comparison}": timestamp})
            | Q(**{field: timestamp, f"pk__{comparison}": identifier})
        )
    prefix = "-" if ascending == previous else ""
    selected = list(query.order_by(prefix + field, prefix + "pk")[: limit + 1])
    rows = selected[:limit]
    if not rows:
        return rows, None, None
    if previous:
        rows.reverse()
    more = len(selected) > limit
    next_cursor = (
        _CURSOR.encode(scope_key, "next", getattr(rows[-1], field), rows[-1].pk)
        if (cursor is not None if previous else more)
        else None
    )
    previous_cursor = (
        _CURSOR.encode(scope_key, "previous", getattr(rows[0], field), rows[0].pk)
        if (more if previous else cursor is not None)
        else None
    )
    return rows, next_cursor, previous_cursor


class FollowUpService:
    def __init__(self, authority, admission, idempotency, *, clock=None):
        self.authority = authority
        self.admission = admission
        self.idempotency = idempotency
        self.clock = clock or timezone.now

    def _context(self, actor, workspace_id, action, *, lock=False):
        return self.authority.authorize(actor, workspace_id, action=action, lock=lock)

    def _admit(self, actor, workspace_id, context, *, write):
        decision = self.admission.admit(
            "write" if write else "read",
            context.actor_type,
            context.actor_id,
            workspace_id,
            actor.source,
        )
        if not decision.allowed:
            raise RateLimited(decision.retry_after)

    def _deals(self, workspace_id, context):
        return _scoped(Deal.objects.filter(workspace_id=workspace_id), context.scope)

    def _deal(self, workspace_id, deal_id, context, *, lock=False):
        query = self._deals(workspace_id, context)
        if lock:
            query = query.select_for_update(of=("self",))
        row = query.filter(pk=deal_id).first()
        if row is None:
            raise LeadNotFound
        return row

    def _follow_ups(self, workspace_id, context):
        return FollowUp.objects.select_related("deal").filter(
            workspace_id=workspace_id, deal__in=self._deals(workspace_id, context)
        )

    def _snapshot(self, receipt, deal, context):
        target = _target(UUID(receipt["assignee_membership_id"]), deal)
        labels = crm_assignee_labels(deal.workspace_id, [target], actor_scope=context.scope)
        return LeadSnapshot(_represented(receipt, target, labels), _etag(receipt["version"]))

    def _assign(self, deal, assignee, context):
        if not validate_active_org_scope(deal.workspace_id, deal.branch_id, deal.department_id):
            raise FollowUpError("assignee_out_of_scope")
        if not validate_crm_assignee(
            deal.workspace_id,
            assignee,
            actor_scope=context.scope,
            branch_id=deal.branch_id,
            department_id=deal.department_id,
            lock=True,
        ):
            raise FollowUpError("assignee_unavailable")

    @_dependencies()
    def read(self, actor, workspace_id, follow_up_id):
        context = self._context(actor, workspace_id, "read")
        self._admit(actor, workspace_id, context, write=False)
        row = self._follow_ups(workspace_id, context).filter(pk=follow_up_id).first()
        if row is None:
            raise LeadNotFound
        return self._snapshot(
            _receipt(row, workspace_time_zone(workspace_id), self.clock()), row.deal, context
        )

    @_dependencies()
    def assignees(self, actor, workspace_id, deal_id, *, limit=25, cursor=None):
        context = self._context(actor, workspace_id, "write")
        self._admit(actor, workspace_id, context, write=False)
        if type(limit) is not int or not 1 <= limit <= 100:
            raise LeadValidation([("limit", "invalid")])
        deal = self._deal(workspace_id, deal_id, context)
        if not validate_active_org_scope(workspace_id, deal.branch_id, deal.department_id):
            raise FollowUpError("assignee_out_of_scope")
        return list_crm_assignees(
            workspace_id,
            actor_scope=context.scope,
            branch_id=deal.branch_id,
            department_id=deal.department_id,
            limit=limit,
            cursor=cursor,
            cursor_context=_cursor_key(workspace_id, context, "assignees", deal.pk),
        )

    @_dependencies()
    def list(
        self,
        actor,
        workspace_id,
        *,
        parent_deal_id=None,
        status="open",
        assigned_to=None,
        assignee_membership_id=None,
        deal_id=None,
        limit=25,
        cursor=None,
    ):
        context = self._context(actor, workspace_id, "read")
        self._admit(actor, workspace_id, context, write=False)
        if status not in ("open", "completed", "cancelled"):
            raise LeadValidation([("status", "invalid")])
        if assigned_to is not None and (
            assigned_to != "me" or assignee_membership_id or context.actor_type != "member"
        ):
            raise LeadValidation([("assigned_to", "invalid")])
        query = self._follow_ups(workspace_id, context).filter(status=status)
        selected_deal = parent_deal_id or deal_id
        if selected_deal is not None:
            self._deal(workspace_id, selected_deal, context)
            query = query.filter(deal_id=selected_deal)
        if assigned_to == "me":
            query = query.filter(assignee_membership_id=context.actor_id)
        elif assignee_membership_id is not None:
            if not crm_assignee_is_visible(
                workspace_id, assignee_membership_id, actor_scope=context.scope
            ):
                raise FollowUpError("assignee_out_of_scope")
            query = query.filter(assignee_membership_id=assignee_membership_id)
        key = _cursor_key(
            workspace_id,
            context,
            "deal_history" if parent_deal_id else "queue",
            status,
            assigned_to,
            assignee_membership_id,
            selected_deal,
        )
        rows, next_cursor, previous_cursor = _page(
            query, key, limit, cursor, ascending=status == "open"
        )
        if not rows:
            return LeadPage([], next_cursor, previous_cursor)
        zone = workspace_time_zone(workspace_id)
        now = self.clock()
        targets = [_target(row.assignee_membership_id, row.deal) for row in rows]
        labels = crm_assignee_labels(workspace_id, targets, actor_scope=context.scope)
        return LeadPage(
            [
                _represented(_receipt(row, zone, now), target, labels)
                for row, target in zip(rows, targets, strict=True)
            ],
            next_cursor,
            previous_cursor,
        )

    @_dependencies()
    def create(self, actor, workspace_id, deal_id, data, *, idempotency_key, request_id):
        pre = self._context(actor, workspace_id, "write")
        self._admit(actor, workspace_id, pre, write=True)
        values = _edit_fields(data, create=True)
        with transaction.atomic():
            context = self._context(actor, workspace_id, "write", lock=True)
            deal = self._deal(workspace_id, deal_id, context, lock=True)
            scope = IdempotencyScope(
                workspace_id,
                context.actor_type,
                context.actor_id,
                "crm.follow_ups.create",
                "POST",
                f"/v1/deals/{deal_id}/follow_ups",
            )

            def apply():
                assignee = UUID(values["assignee_membership_id"])
                self._assign(deal, assignee, context)
                zone = workspace_time_zone(workspace_id)
                now = self.clock()
                row = FollowUp.objects.create(
                    workspace_id=workspace_id,
                    deal=deal,
                    title=values["title"],
                    assignee_membership_id=assignee,
                    due_at=_due_at(values, zone),
                    status="open",
                    version=1,
                    created_by_type=context.actor_type,
                    created_by_id=context.actor_id,
                    created_at=now,
                    updated_at=now,
                )
                self._record(row, context, request_id, "created")
                return 201, _receipt(row, zone, now)

            outcome = self.idempotency.run_atomic(scope, idempotency_key, values, apply)
            if (
                outcome.replayed
                and not FollowUp.objects.filter(
                    pk=outcome.body["id"], workspace_id=workspace_id, deal=deal
                ).exists()
            ):
                raise LeadNotFound
            return self._snapshot(outcome.body, deal, context), outcome.replayed

    @_dependencies()
    def update(
        self, actor, workspace_id, follow_up_id, data, *, expected_etag, idempotency_key, request_id
    ):
        action = (
            "complete" if isinstance(data, dict) and data.get("status") == "completed" else "write"
        )
        pre = self._context(actor, workspace_id, action)
        self._admit(actor, workspace_id, pre, write=True)
        values = _edit_fields(data)
        if expected_etag is None:
            raise LeadPreconditionRequired
        try:
            version = parse_etag(expected_etag)
        except ValueError as error:
            raise LeadValidation([("if_match", "invalid")]) from error
        with transaction.atomic():
            context = self._context(actor, workspace_id, action, lock=True)
            deal_id = (
                self._follow_ups(workspace_id, context)
                .filter(pk=follow_up_id)
                .values_list("deal_id", flat=True)
                .first()
            )
            if deal_id is None:
                raise LeadNotFound
            deal = self._deal(workspace_id, deal_id, context, lock=True)
            row = (
                FollowUp.objects.select_for_update()
                .filter(pk=follow_up_id, workspace_id=workspace_id, deal_id=deal.pk)
                .first()
            )
            if row is None:
                raise LeadNotFound
            if action == "complete":
                _confirmed_assignee(row, context)
            scope = IdempotencyScope(
                workspace_id,
                context.actor_type,
                context.actor_id,
                "crm.follow_ups.update",
                "PATCH",
                f"/v1/follow_ups/{follow_up_id}",
            )

            def apply():
                if row.version != version:
                    raise StaleLead
                if row.status != "open":
                    raise FollowUpError("follow_up_terminal")
                zone = workspace_time_zone(workspace_id)
                now = self.clock()
                updated_at = max(now, row.updated_at + timedelta(microseconds=1))
                if "status" in values:
                    row.status = transition(row.status, values["status"])
                    row.resolved_at = updated_at
                    fields = ["status", "resolved_at"]
                    change = row.status
                else:
                    fields = self._edit(row, values, zone, deal, context)
                    change = "updated"
                if fields:
                    row.version += 1
                    row.updated_at = updated_at
                    row.save(update_fields=[*fields, "version", "updated_at"])
                    self._record(row, context, request_id, change)
                return 200, _receipt(row, zone, now)

            outcome = self.idempotency.run_atomic(
                scope, idempotency_key, {"values": values, "version": version}, apply
            )
            return self._snapshot(outcome.body, deal, context), outcome.replayed

    def _edit(self, row, values, zone, deal, context):
        proposed = {}
        if "title" in values:
            proposed["title"] = values["title"]
        if "assignee_membership_id" in values:
            proposed["assignee_membership_id"] = UUID(values["assignee_membership_id"])
        if "due_local" in values:
            proposed["due_at"] = _due_at(values, zone)
        changed = []
        for field, value in proposed.items():
            if getattr(row, field) == value:
                continue
            if field == "assignee_membership_id":
                self._assign(deal, value, context)
            setattr(row, field, value)
            changed.append(field)
        return changed

    def _record(self, row, context, request_id, change):
        DealActivity.objects.create(
            workspace_id=row.workspace_id,
            deal_id=row.deal_id,
            kind=f"follow_up_{change}",
            follow_up_id=row.pk,
            actor_type=context.actor_type,
            actor_id=context.actor_id,
            request_id=request_id,
            occurred_at=row.updated_at,
        )
        metadata = {
            "id": str(row.pk),
            "deal_id": str(row.deal_id),
            "version": row.version,
        }
        record_follow_up_audit(
            row.workspace_id,
            context.actor_id,
            action=f"follow_up.{change}",
            occurred_at=row.updated_at,
            metadata={**metadata, "actor_type": context.actor_type},
            request_id=request_id,
        )
        record_event(
            workspace_id=row.workspace_id,
            event_type=f"follow_up.{change}",
            occurred_at=row.updated_at,
            request_id=request_id,
            actor_type=context.actor_type,
            actor_id=context.actor_id,
            data={**metadata, "object": "follow_up"},
        )
