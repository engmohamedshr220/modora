from datetime import timedelta

from django.db import DatabaseError, InterfaceError, OperationalError, transaction
from django.utils import timezone

from apps.crm.application.ports import (
    LeadPreconditionRequired,
    LeadSnapshot,
    LeadValidation,
    RateLimited,
    StaleLead,
    Unavailable,
)
from apps.crm.domain.pipeline import (
    default_stages,
    normalize_code,
    normalize_label,
    parse_etag,
    validate_stages,
)
from apps.crm.models import Deal, Pipeline, PipelineStage
from apps.identity.application.ports import DependencyUnavailable
from apps.integrations.application.events import record_event
from apps.integrations.application.idempotency import IdempotencyScope
from apps.workspaces.application.audit import record_deal_pipeline_audit
from apps.workspaces.application.ports import Unavailable as WorkspaceUnavailable


class StageOccupied(Exception):
    def __init__(self, stage_code):
        self.stage_code = stage_code
        super().__init__("Pipeline stage is occupied.")


def _ordered(stages):
    return sorted(
        stages,
        key=lambda s: (
            0
            if s["kind"] == "open" and s["state"] == "active"
            else 1
            if s["kind"] == "won"
            else 2
            if s["kind"] == "lost"
            else 3,
            s["position"] if s["position"] is not None else 0,
            s["code"],
        ),
    )


def _representation(pipeline):
    if pipeline is None:
        return {"version": 0, "stages": default_stages()}
    stages = list(
        pipeline.stages.values("code", "label_en", "label_ar", "kind", "state", "position")
    )
    return {"version": pipeline.version, "stages": _ordered(stages)}


def _normalize(data):
    if (
        not isinstance(data, dict)
        or set(data) != {"stages"}
        or not isinstance(data["stages"], list)
    ):
        raise LeadValidation([("stages", "invalid")])
    if not 1 <= len(data["stages"]) <= 50:
        raise LeadValidation([("stages", "invalid")])
    result = []
    for item in data["stages"]:
        if not isinstance(item, dict) or set(item) != {
            "code",
            "label_en",
            "label_ar",
            "state",
            "position",
        }:
            raise LeadValidation([("stages", "invalid")])
        if not isinstance(item["state"], str) or not (
            item["position"] is None or type(item["position"]) is int
        ):
            raise LeadValidation([("stages", "invalid")])
        try:
            result.append(
                {
                    "code": normalize_code(item["code"]),
                    "label_en": normalize_label(item["label_en"]),
                    "label_ar": normalize_label(item["label_ar"]),
                    "state": item["state"],
                    "position": item["position"],
                }
            )
        except ValueError as error:
            raise LeadValidation([(str(error), "invalid")]) from error
    return sorted(result, key=lambda s: s["code"])


def _changed_fields(before, after):
    old = {s["code"]: s for s in before if s["kind"] == "open"}
    new = {s["code"]: s for s in after}
    changed = set()
    if new.keys() - old.keys():
        changed.add("stages")
    for code in old.keys() & new.keys():
        if any(old[code][key] != new[code][key] for key in ("label_en", "label_ar")):
            changed.add("labels")
        if old[code]["state"] != new[code]["state"]:
            changed.add("state")
    old_order = [
        s["code"]
        for s in sorted(
            old.values(), key=lambda s: s["position"] if s["position"] is not None else -1
        )
        if s["state"] == "active"
    ]
    new_order = [
        s["code"]
        for s in sorted(
            new.values(), key=lambda s: s["position"] if s["position"] is not None else -1
        )
        if s["state"] == "active"
    ]
    if old_order != new_order:
        changed.add("order")
    return sorted(changed)


class PipelineService:
    def __init__(self, authority, admission, idempotency, *, clock=None):
        self.authority = authority
        self.admission = admission
        self.idempotency = idempotency
        self.clock = clock or timezone.now

    def _admit(self, context, workspace_id, source, *, write):
        decision = self.admission.admit(
            "write" if write else "read", context.actor_type, context.actor_id, workspace_id, source
        )
        if not decision.allowed:
            raise RateLimited(decision.retry_after)

    def read(self, actor, workspace_id):
        try:
            context = self.authority.authorize(actor, workspace_id, write=False, lock=False)
            self._admit(context, workspace_id, actor.source, write=False)
            rows = list(
                Pipeline.objects.filter(workspace_id=workspace_id).values(
                    "version",
                    "stages__code",
                    "stages__label_en",
                    "stages__label_ar",
                    "stages__kind",
                    "stages__state",
                    "stages__position",
                )
            )
            if not rows:
                body = {"version": 0, "stages": default_stages()}
            else:
                stages = [
                    {
                        "code": row["stages__code"],
                        "label_en": row["stages__label_en"],
                        "label_ar": row["stages__label_ar"],
                        "kind": row["stages__kind"],
                        "state": row["stages__state"],
                        "position": row["stages__position"],
                    }
                    for row in rows
                    if row["stages__code"] is not None
                ]
                body = {"version": rows[0]["version"], "stages": _ordered(stages)}
            return LeadSnapshot(body, f'"v{body["version"]}"')
        except WorkspaceUnavailable as error:
            raise Unavailable(error.retry_after) from error
        except (DatabaseError, InterfaceError, OperationalError, DependencyUnavailable) as error:
            raise Unavailable from error

    def update(self, actor, workspace_id, data, *, expected_etag, idempotency_key, request_id):
        try:
            pre = self.authority.authorize(actor, workspace_id, pipeline_write=True, lock=False)
            self._admit(pre, workspace_id, actor.source, write=True)
            if expected_etag is None:
                raise LeadPreconditionRequired
            try:
                expected = parse_etag(expected_etag)
            except ValueError as error:
                raise LeadValidation([("if_match", "invalid")]) from error
            normalized = _normalize(data)
            scope = IdempotencyScope(
                workspace_id,
                pre.actor_type,
                pre.actor_id,
                "crm.pipeline.update",
                "PUT",
                "/v1/pipeline",
            )
            with transaction.atomic():
                context = self.authority.authorize(
                    actor, workspace_id, pipeline_write=True, lock=True
                )

                def apply():
                    pipeline = (
                        Pipeline.objects.select_for_update()
                        .filter(workspace_id=workspace_id)
                        .first()
                    )
                    current = _representation(pipeline)
                    if current["version"] != expected:
                        raise StaleLead
                    try:
                        stages = validate_stages(normalized, current["stages"])
                    except ValueError as error:
                        raise LeadValidation([(str(error), "invalid")]) from error
                    changed = _changed_fields(current["stages"], stages)
                    if not changed:
                        return 200, {"version": current["version"]}
                    before = {s["code"]: s for s in current["stages"]}
                    archived = [
                        s["code"]
                        for s in stages
                        if s["state"] == "archived" and before[s["code"]]["state"] == "active"
                    ]
                    occupied = (
                        Deal.objects.filter(workspace_id=workspace_id, stage__code__in=archived)
                        .order_by("stage__code")
                        .values_list("stage__code", flat=True)
                        .first()
                    )
                    if occupied is not None:
                        raise StageOccupied(occupied)
                    now = self.clock()
                    if pipeline is None:
                        pipeline = Pipeline.objects.create(
                            workspace_id=workspace_id, version=0, created_at=now, updated_at=now
                        )
                        PipelineStage.objects.bulk_create(
                            [
                                PipelineStage(pipeline=pipeline, **stage)
                                for stage in default_stages()
                            ]
                        )
                    rows = {
                        stage.code: stage
                        for stage in PipelineStage.objects.filter(pipeline=pipeline, kind="open")
                    }
                    new_rows = []
                    for values in stages:
                        row = rows.get(values["code"])
                        if row is None:
                            new_rows.append(PipelineStage(pipeline=pipeline, kind="open", **values))
                        else:
                            for key in ("label_en", "label_ar", "state", "position"):
                                setattr(row, key, values[key])
                    PipelineStage.objects.bulk_update(
                        rows.values(), ["label_en", "label_ar", "state", "position"]
                    )
                    PipelineStage.objects.bulk_create(new_rows)
                    pipeline.version += 1
                    pipeline.updated_at = max(now, pipeline.updated_at + timedelta(microseconds=1))
                    pipeline.save(update_fields=["version", "updated_at"])
                    event_data = {
                        "object": "pipeline",
                        "version": pipeline.version,
                        "changed_fields": changed,
                    }
                    record_event(
                        workspace_id=workspace_id,
                        event_type="pipeline.updated",
                        occurred_at=now,
                        request_id=request_id,
                        actor_type=context.actor_type,
                        actor_id=context.actor_id,
                        data=event_data,
                    )
                    record_deal_pipeline_audit(
                        workspace_id,
                        context.actor_id,
                        action="pipeline.updated",
                        occurred_at=now,
                        metadata={
                            "version": pipeline.version,
                            "changed_fields": changed,
                            "actor_type": context.actor_type,
                        },
                        request_id=request_id,
                    )
                    return 200, {"version": pipeline.version}

                outcome = self.idempotency.run_atomic(
                    scope,
                    idempotency_key,
                    {"stages": normalized, "expected_version": expected},
                    apply,
                )
            return LeadSnapshot(outcome.body, f'"v{outcome.body["version"]}"'), outcome.replayed
        except WorkspaceUnavailable as error:
            raise Unavailable(error.retry_after) from error
        except (DatabaseError, InterfaceError, OperationalError, DependencyUnavailable) as error:
            raise Unavailable from error
