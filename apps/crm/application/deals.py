from datetime import UTC, timedelta
from hashlib import sha256

from django.db import DatabaseError, InterfaceError, OperationalError, transaction
from django.db.models import Q
from django.utils import timezone

from apps.crm.application.ports import (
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
from apps.crm.domain.deals import normalize_title, parse_etag, transition
from apps.crm.domain.pipeline import default_stages, normalize_code
from apps.crm.models import Deal, DealActivity, Lead, Pipeline, PipelineStage
from apps.identity.application.ports import DependencyUnavailable
from apps.integrations.application.events import record_event
from apps.integrations.application.idempotency import IdempotencyScope
from apps.workspaces.application.audit import record_deal_pipeline_audit
from apps.workspaces.application.permissions import validate_active_org_scope
from apps.workspaces.application.ports import Unavailable as WorkspaceUnavailable
from modora.api.pagination import SignedCursorCodec

_DEAL_CURSOR = SignedCursorCodec("crm.deals.cursor")
_ACTIVITY_CURSOR = SignedCursorCodec("crm.deal_activity.cursor")


class DealAlreadyExists(Exception):
    def __init__(self, deal_id):
        self.deal_id = str(deal_id)
        super().__init__("Deal already exists.")


class LeadScopeInactive(Exception):
    pass


class InvalidStateTransition(Exception):
    pass


def _utc_iso(value):
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _etag(version):
    return f'"v{version}"'


def deal_body(row):
    return {
        "id": str(row.pk),
        "workspace_id": str(row.workspace_id),
        "lead_id": str(row.lead_id),
        "branch_id": str(row.branch_id) if row.branch_id else None,
        "department_id": str(row.department_id) if row.department_id else None,
        "assignee_membership_id": str(row.assignee_membership_id)
        if row.assignee_membership_id
        else None,
        "title": row.title,
        "stage_code": row.stage.code,
        "version": row.version,
        "created_at": _utc_iso(row.created_at),
        "updated_at": _utc_iso(row.updated_at),
    }


def _scoped(query, scope):
    if scope.is_workspace_wide:
        return query
    if scope.branch_id is None:
        return query.none()
    query = query.filter(branch_id=scope.branch_id)
    if scope.department_id is not None:
        query = query.filter(department_id=scope.department_id)
    return query


def _scope_key(workspace_id, context, endpoint, value):
    return sha256(
        repr(
            (
                str(workspace_id),
                context.actor_type,
                str(context.actor_id),
                str(context.scope.branch_id),
                str(context.scope.department_id),
                endpoint,
                value,
            )
        ).encode()
    ).hexdigest()


def _page(query, codec, scope_key, limit, cursor, time_field):
    if type(limit) is not int or not 1 <= limit <= 100:
        raise LeadValidation([("limit", "invalid")])
    if cursor is not None:
        try:
            direction, boundary, identifier = codec.decode(cursor, scope_key)
            if direction != "next":
                raise ValueError
        except ValueError as error:
            raise LeadValidation([("cursor", "invalid")]) from error
        query = query.filter(
            Q(**{f"{time_field}__lt": boundary}) | Q(**{time_field: boundary, "pk__lt": identifier})
        )
    rows = list(query.order_by(f"-{time_field}", "-pk")[: limit + 1])
    more = len(rows) > limit
    rows = rows[:limit]
    next_cursor = (
        codec.encode(scope_key, "next", getattr(rows[-1], time_field), rows[-1].pk)
        if rows and more
        else None
    )
    return rows, next_cursor


def _initialize_pipeline(workspace_id, now):
    pipeline = Pipeline.objects.filter(workspace_id=workspace_id).first()
    if pipeline is None:
        pipeline = Pipeline.objects.create(
            workspace_id=workspace_id, version=0, created_at=now, updated_at=now
        )
        PipelineStage.objects.bulk_create(
            [PipelineStage(pipeline=pipeline, **stage) for stage in default_stages()]
        )
    return pipeline


class DealService:
    def __init__(self, authority, admission, idempotency, *, clock=None):
        self.authority = authority
        self.admission = admission
        self.idempotency = idempotency
        self.clock = clock or timezone.now

    def _authorize(self, actor, workspace_id, *, write=False, lock=False):
        return self.authority.authorize(actor, workspace_id, write=write, lock=lock)

    def _admit(self, context, workspace_id, source, *, write):
        decision = self.admission.admit(
            "write" if write else "read", context.actor_type, context.actor_id, workspace_id, source
        )
        if not decision.allowed:
            raise RateLimited(decision.retry_after)

    def _lead(self, workspace_id, lead_id, context, *, lock=False):
        query = _scoped(Lead.objects.filter(workspace_id=workspace_id), context.scope)
        if lock:
            query = query.select_for_update()
        row = query.filter(pk=lead_id).first()
        if row is None:
            raise LeadNotFound
        return row

    def _deal(self, workspace_id, deal_id, context, *, lock=False):
        query = _scoped(
            Deal.objects.filter(workspace_id=workspace_id), context.scope
        ).select_related("stage")
        if lock:
            query = query.select_for_update(of=("self",))
        row = query.filter(pk=deal_id).first()
        if row is None:
            raise LeadNotFound
        return row

    def _write_context(self, actor, workspace_id, context):
        if isinstance(actor, LeadSessionActor):
            return self._authorize(actor, workspace_id, write=True, lock=True)
        return context

    def _initial_context(self, actor, workspace_id):
        return self._authorize(actor, workspace_id, write=not isinstance(actor, LeadSessionActor))

    def _locked_context(self, actor, workspace_id):
        return self._authorize(
            actor, workspace_id, write=not isinstance(actor, LeadSessionActor), lock=True
        )

    def _scope(self, context, workspace_id, operation, method, route):
        return IdempotencyScope(
            workspace_id, context.actor_type, context.actor_id, operation, method, route
        )

    def _record(self, row, context, request_id, kind, from_code=None):
        code = row.stage.code
        DealActivity.objects.create(
            workspace_id=row.workspace_id,
            deal=row,
            kind=kind,
            from_stage_code=from_code,
            to_stage_code=code,
            actor_type=context.actor_type,
            actor_id=context.actor_id,
            request_id=request_id,
            occurred_at=row.updated_at,
        )
        action = "deal.created" if kind == "created" else "deal.stage_changed"
        data = {"object": "deal", "id": str(row.pk), "version": row.version}
        if kind == "created":
            data.update(lead_id=str(row.lead_id), stage_code=code)
        else:
            data.update(from_stage_code=from_code, to_stage_code=code)
        record_event(
            workspace_id=row.workspace_id,
            event_type=action,
            occurred_at=row.updated_at,
            request_id=request_id,
            actor_type=context.actor_type,
            actor_id=context.actor_id,
            data=data,
        )
        metadata = {key: value for key, value in data.items() if key != "object"}
        metadata["actor_type"] = context.actor_type
        record_deal_pipeline_audit(
            row.workspace_id,
            context.actor_id,
            action=action,
            occurred_at=row.updated_at,
            metadata=metadata,
            request_id=request_id,
        )

    def convert(self, actor, workspace_id, lead_id, data, *, idempotency_key, request_id):
        try:
            pre = self._initial_context(actor, workspace_id)
            self._admit(pre, workspace_id, actor.source, write=True)
            with transaction.atomic():
                context = self._locked_context(actor, workspace_id)
                lead = self._lead(workspace_id, lead_id, context, lock=True)
                existing = _scoped(
                    Deal.objects.filter(workspace_id=workspace_id, lead_id=lead.pk), context.scope
                ).first()
                if (
                    existing is None
                    and Deal.objects.filter(workspace_id=workspace_id, lead_id=lead.pk).exists()
                ):
                    raise LeadNotFound
                context = self._write_context(actor, workspace_id, context)
                if not isinstance(data, dict) or set(data) != {"title"}:
                    raise LeadValidation([("body", "invalid")])
                try:
                    title = normalize_title(data["title"])
                except ValueError as error:
                    raise LeadValidation([("title", "invalid")]) from error
                scope = self._scope(
                    context, workspace_id, "crm.deals.convert", "POST", f"/v1/leads/{lead.pk}/deal"
                )

                def apply():
                    if existing is not None:
                        raise DealAlreadyExists(existing.pk)
                    if not validate_active_org_scope(
                        workspace_id, lead.branch_id, lead.department_id
                    ):
                        raise LeadScopeInactive
                    now = self.clock()
                    pipeline = _initialize_pipeline(workspace_id, now)
                    stage = (
                        PipelineStage.objects.filter(pipeline=pipeline, kind="open", state="active")
                        .order_by("position", "code")
                        .first()
                    )
                    if stage is None:
                        raise InvalidStateTransition
                    row = Deal.objects.create(
                        workspace_id=workspace_id,
                        lead=lead,
                        branch_id=lead.branch_id,
                        department_id=lead.department_id,
                        assignee_membership_id=lead.assignee_membership_id,
                        title=title,
                        stage=stage,
                        version=1,
                        created_at=now,
                        updated_at=now,
                    )
                    self._record(row, context, request_id, "created")
                    return 201, {
                        "id": str(row.pk),
                        "workspace_id": str(workspace_id),
                        "lead_id": str(lead.pk),
                        "version": 1,
                        "created_at": _utc_iso(now),
                        "updated_at": _utc_iso(now),
                    }

                outcome = self.idempotency.run_atomic(
                    scope, idempotency_key, {"title": title}, apply
                )
                self._deal(workspace_id, outcome.body["id"], context)
                return LeadSnapshot(outcome.body, _etag(outcome.body["version"])), outcome.replayed
        except WorkspaceUnavailable as error:
            raise Unavailable(error.retry_after) from error
        except (DatabaseError, InterfaceError, OperationalError, DependencyUnavailable) as error:
            raise Unavailable from error

    def list(self, actor, workspace_id, *, limit=25, cursor=None, stage=None):
        try:
            context = self._authorize(actor, workspace_id)
            self._admit(context, workspace_id, actor.source, write=False)
            query = _scoped(
                Deal.objects.filter(workspace_id=workspace_id), context.scope
            ).select_related("stage")
            if stage is not None:
                try:
                    normalize_code(stage)
                except ValueError as error:
                    raise LeadValidation([("stage", "invalid")]) from error
                default_codes = {item["code"] for item in default_stages()}
                exists = PipelineStage.objects.filter(pipeline_id=workspace_id, code=stage).exists()
                if not exists and stage not in default_codes:
                    raise LeadValidation([("stage", "invalid")])
                query = query.filter(stage__code=stage, stage__pipeline_id=workspace_id)
            key = _scope_key(workspace_id, context, "deals", stage)
            rows, next_cursor = _page(query, _DEAL_CURSOR, key, limit, cursor, "created_at")
            return LeadPage([deal_body(row) for row in rows], next_cursor, None)
        except WorkspaceUnavailable as error:
            raise Unavailable(error.retry_after) from error
        except (DatabaseError, InterfaceError, OperationalError, DependencyUnavailable) as error:
            raise Unavailable from error

    def read(self, actor, workspace_id, deal_id):
        try:
            context = self._authorize(actor, workspace_id)
            self._admit(context, workspace_id, actor.source, write=False)
            row = self._deal(workspace_id, deal_id, context)
            return LeadSnapshot(deal_body(row), _etag(row.version))
        except WorkspaceUnavailable as error:
            raise Unavailable(error.retry_after) from error
        except (DatabaseError, InterfaceError, OperationalError, DependencyUnavailable) as error:
            raise Unavailable from error

    def related_link(self, actor, workspace_id, lead_id, *, admit=True):
        """Return a linked ID only to callers currently allowed to read the deal."""
        try:
            context = self._authorize(actor, workspace_id)
            if admit:
                self._admit(context, workspace_id, actor.source, write=False)
            query = _scoped(
                Deal.objects.filter(workspace_id=workspace_id, lead_id=lead_id), context.scope
            )
            identifier = query.values_list("pk", flat=True).first()
            return str(identifier) if identifier is not None else None
        except (LeadNotFound, LeadPermissionDenied, LeadEntitlementRequired):
            return None
        except WorkspaceUnavailable as error:
            raise Unavailable(error.retry_after) from error
        except (DatabaseError, InterfaceError, OperationalError, DependencyUnavailable) as error:
            raise Unavailable from error

    def activity(self, actor, workspace_id, deal_id, *, limit=25, cursor=None):
        try:
            context = self._authorize(actor, workspace_id)
            self._admit(context, workspace_id, actor.source, write=False)
            row = self._deal(workspace_id, deal_id, context)
            query = DealActivity.objects.filter(workspace_id=workspace_id, deal_id=row.pk)
            key = _scope_key(workspace_id, context, "activity", str(row.pk))
            rows, next_cursor = _page(query, _ACTIVITY_CURSOR, key, limit, cursor, "occurred_at")
            return LeadPage(
                [
                    {
                        "id": str(item.pk),
                        "kind": item.kind,
                        **(
                            {"follow_up_id": str(item.follow_up_id)}
                            if item.follow_up_id is not None
                            else {}
                        ),
                        "from_stage_code": item.from_stage_code,
                        "to_stage_code": item.to_stage_code,
                        "actor_type": item.actor_type,
                        "actor_id": str(item.actor_id),
                        "request_id": str(item.request_id),
                        "occurred_at": _utc_iso(item.occurred_at),
                    }
                    for item in rows
                ],
                next_cursor,
                None,
            )
        except WorkspaceUnavailable as error:
            raise Unavailable(error.retry_after) from error
        except (DatabaseError, InterfaceError, OperationalError, DependencyUnavailable) as error:
            raise Unavailable from error

    def move(
        self, actor, workspace_id, deal_id, data, *, expected_etag, idempotency_key, request_id
    ):
        try:
            pre = self._initial_context(actor, workspace_id)
            self._admit(pre, workspace_id, actor.source, write=True)
            with transaction.atomic():
                context = self._locked_context(actor, workspace_id)
                row = self._deal(workspace_id, deal_id, context, lock=True)
                context = self._write_context(actor, workspace_id, context)
                if expected_etag is None:
                    raise LeadPreconditionRequired
                try:
                    version = parse_etag(expected_etag)
                except ValueError as error:
                    raise LeadValidation([("if_match", "invalid")]) from error
                if not isinstance(data, dict) or set(data) != {"stage_code"}:
                    raise LeadValidation([("body", "invalid")])
                try:
                    code = normalize_code(data["stage_code"])
                except ValueError as error:
                    raise LeadValidation([("stage_code", "invalid")]) from error
                scope = self._scope(
                    context,
                    workspace_id,
                    "crm.deals.move_stage",
                    "PATCH",
                    f"/v1/deals/{row.pk}/stage",
                )

                def apply():
                    if row.version != version:
                        raise StaleLead
                    target = PipelineStage.objects.filter(
                        pipeline_id=workspace_id, code=code
                    ).first()
                    if target is None:
                        raise LeadValidation([("stage_code", "invalid")])
                    try:
                        changed = transition(
                            row.stage.kind, row.stage.code, target.code, target.state
                        )
                    except ValueError as error:
                        raise InvalidStateTransition from error
                    if changed:
                        previous = row.stage.code
                        row.stage = target
                        row.version += 1
                        row.updated_at = max(
                            self.clock(), row.updated_at + timedelta(microseconds=1)
                        )
                        row.save(update_fields=["stage", "version", "updated_at"])
                        self._record(row, context, request_id, "stage_changed", previous)
                    return 200, {
                        "id": str(row.pk),
                        "version": row.version,
                        "stage_code": row.stage.code,
                        "updated_at": _utc_iso(row.updated_at),
                    }

                outcome = self.idempotency.run_atomic(
                    scope, idempotency_key, {"stage_code": code, "version": version}, apply
                )
                return LeadSnapshot(outcome.body, _etag(outcome.body["version"])), outcome.replayed
        except WorkspaceUnavailable as error:
            raise Unavailable(error.retry_after) from error
        except (DatabaseError, InterfaceError, OperationalError, DependencyUnavailable) as error:
            raise Unavailable from error
