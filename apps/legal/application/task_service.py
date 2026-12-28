from datetime import UTC
from uuid import UUID

from django.db import DatabaseError, InterfaceError, OperationalError, transaction
from django.utils import timezone

from apps.identity.application.ports import DependencyUnavailable
from apps.integrations.application.events import record_legal_task_event
from apps.integrations.application.idempotency import IdempotencyScope, IdempotencyService
from apps.legal.application.authority import LegalAuthority
from apps.legal.application.case_selectors import lock_scoped_case
from apps.legal.application.case_service import monotonic_now, require_expected_version
from apps.legal.application.ports import CursorPage, LegalAdmissionPort, ResourceSnapshot
from apps.legal.application.task_selectors import (
    get_scoped_task,
    list_tasks_page,
    snapshot_for_task,
)
from apps.legal.domain.case_validation import format_etag
from apps.legal.domain.errors import (
    InvalidCaseTransition,
    InvalidLegalInput,
    InvalidTaskTransition,
    LegalNotFound,
    LegalPreconditionFailed,
    LegalRateLimited,
    LegalUnavailable,
)
from apps.legal.domain.task_validation import (
    parse_utc_datetime_or_none,
    validate_task_create,
    validate_task_patch,
)
from apps.legal.domain.transitions import (
    TASK_PRIORITIES,
    TASK_STATUSES,
    can_edit_case,
    can_edit_task,
    next_task_status,
)
from apps.legal.models import CaseTask
from apps.workspaces.application.audit import record_legal_audit
from apps.workspaces.application.legal_members import (
    get_active_legal_member,
    legal_member_covers_scope,
)
from apps.workspaces.application.ports import Unavailable as WorkspaceUnavailable
from apps.workspaces.domain.audit import (
    CASE_TASK_CANCELLED,
    CASE_TASK_COMPLETED,
    CASE_TASK_CREATED,
    CASE_TASK_UPDATED,
)


def _task_audit_metadata(task: CaseTask, actor_type: str, **extra) -> dict:
    """Strictly PII-free task audit metadata (zero title/description)."""
    meta = {
        "case_id": str(task.case_id),
        "task_id": str(task.pk),
        "status": task.status,
        "priority": task.priority,
        "version": task.version,
        "actor_type": actor_type,
    }
    meta.update(extra)
    return meta


def _validate_assignee(workspace_id: UUID, assignee_id: UUID | None, branch_id, department_id):
    if assignee_id is None:
        return
    member = get_active_legal_member(workspace_id, assignee_id)
    if member is None or not legal_member_covers_scope(member, branch_id, department_id):
        raise InvalidLegalInput([("assignee_account_id", "invalid")])


def _idem_task_payload(data: dict) -> dict:
    out = {}
    for key, value in data.items():
        if isinstance(value, UUID):
            out[key] = str(value)
        elif hasattr(value, "astimezone"):
            out[key] = value.astimezone(UTC).isoformat().replace("+00:00", "Z")
        else:
            out[key] = value
    return out


class TaskService:
    def __init__(
        self,
        authority: LegalAuthority,
        admission: LegalAdmissionPort,
        idempotency: IdempotencyService,
        *,
        clock=None,
    ):
        self.authority = authority
        self.admission = admission
        self.idempotency = idempotency
        self.clock = clock or timezone.now

    def _admit(self, action: str, context, workspace_id: UUID, source: str) -> None:
        decision = self.admission.admit(
            action, context.actor_type, context.actor_id, workspace_id, source
        )
        if not decision.allowed:
            raise LegalRateLimited(decision.retry_after)

    def _authorize(self, actor, workspace_id: UUID, *, write: bool, lock: bool):
        try:
            return self.authority.authorize_tasks(actor, workspace_id, write=write, lock=lock)
        except (DependencyUnavailable, WorkspaceUnavailable) as error:
            raise LegalUnavailable from error

    def _clean_list_filters(self, filters: dict | None, context) -> dict:
        cleaned = dict(filters or {})
        if "status" in cleaned and cleaned["status"] not in TASK_STATUSES:
            raise InvalidLegalInput([("status", "invalid")])
        if "priority" in cleaned and cleaned["priority"] not in TASK_PRIORITIES:
            raise InvalidLegalInput([("priority", "invalid")])
        if cleaned.get("assigned_to_me") is True and context.account_id is None:
            raise InvalidLegalInput([("assigned_to_me", "invalid")])
        if "due_before" in cleaned:
            parsed_due, err = parse_utc_datetime_or_none(cleaned["due_before"], "due_before")
            if err or parsed_due is None:
                raise InvalidLegalInput([("due_before", "invalid")])
            cleaned["due_before"] = parsed_due
        return cleaned

    def list_case_tasks(
        self,
        actor,
        workspace_id: UUID,
        case_id: UUID,
        *,
        limit: int = 20,
        cursor: str | None = None,
        filters: dict | None = None,
    ) -> CursorPage:
        context = self._authorize(actor, workspace_id, write=False, lock=False)
        self._admit("read", context, workspace_id, actor.source)
        cleaned = self._clean_list_filters(filters, context)
        try:
            return list_tasks_page(
                workspace_id,
                context.actor_type,
                context.actor_id,
                context.scope,
                case_id=case_id,
                limit=limit,
                cursor=cursor,
                filters=cleaned,
                now=self.clock(),
                account_id=context.account_id,
            )
        except (OperationalError, InterfaceError, DatabaseError) as error:
            raise LegalUnavailable from error

    def list_workspace_tasks(
        self,
        actor,
        workspace_id: UUID,
        *,
        limit: int = 20,
        cursor: str | None = None,
        filters: dict | None = None,
    ) -> CursorPage:
        context = self._authorize(actor, workspace_id, write=False, lock=False)
        self._admit("read", context, workspace_id, actor.source)
        cleaned = self._clean_list_filters(filters, context)
        try:
            return list_tasks_page(
                workspace_id,
                context.actor_type,
                context.actor_id,
                context.scope,
                case_id=None,
                limit=limit,
                cursor=cursor,
                filters=cleaned,
                now=self.clock(),
                account_id=context.account_id,
            )
        except (OperationalError, InterfaceError, DatabaseError) as error:
            raise LegalUnavailable from error

    def get_task(self, actor, workspace_id: UUID, task_id: UUID) -> ResourceSnapshot:
        context = self._authorize(actor, workspace_id, write=False, lock=False)
        self._admit("read", context, workspace_id, actor.source)
        try:
            task = get_scoped_task(workspace_id, task_id, context.scope, lock=False)
            return snapshot_for_task(task)
        except (OperationalError, InterfaceError, DatabaseError) as error:
            raise LegalUnavailable from error

    def create_task(
        self,
        actor,
        workspace_id: UUID,
        case_id: UUID,
        raw_payload: object,
        *,
        idempotency_key: str | None,
        request_id: str | UUID,
    ) -> tuple[ResourceSnapshot, bool]:
        context = self._authorize(actor, workspace_id, write=True, lock=False)
        self._admit("write", context, workspace_id, actor.source)
        parsed = validate_task_create(raw_payload)
        parsed_request_id = UUID(str(request_id))

        def _execute():
            locked = self._authorize(actor, workspace_id, write=True, lock=True)
            case = lock_scoped_case(workspace_id, case_id, locked.scope)
            if not can_edit_case(case.status):
                raise InvalidCaseTransition
            _validate_assignee(
                workspace_id,
                parsed["assignee_account_id"],
                case.branch_id,
                case.department_id,
            )
            now = self.clock()
            task = CaseTask.objects.create(
                workspace_id=workspace_id,
                case=case,
                title=parsed["title"],
                description=parsed["description"],
                priority=parsed["priority"],
                status="todo",
                due_at=parsed["due_at"],
                assignee_account_id=parsed["assignee_account_id"],
                completed_at=None,
                version=1,
                created_at=now,
                updated_at=now,
            )
            record_legal_audit(
                workspace_id,
                locked.actor_id,
                action=CASE_TASK_CREATED,
                occurred_at=now,
                metadata=_task_audit_metadata(task, locked.actor_type),
                request_id=parsed_request_id,
            )
            record_legal_task_event(
                workspace_id=workspace_id,
                event_type="case_task.created",
                task_id=task.pk,
                case_id=case.pk,
                status=task.status,
                priority=task.priority,
                version=task.version,
                updated_at=now,
                request_id=parsed_request_id,
                actor_type=locked.actor_type,
                actor_id=locked.actor_id,
                assignee_account_id=task.assignee_account_id,
                due_at=task.due_at,
                branch_id=case.branch_id,
                department_id=case.department_id,
            )
            return 201, snapshot_for_task(task).body

        try:
            if idempotency_key is not None:
                idem_scope = IdempotencyScope(
                    workspace_id=workspace_id,
                    caller_type=context.actor_type,
                    caller_id=context.actor_id,
                    operation="legal.case_task.create",
                    method="POST",
                    route=f"/v1/cases/{case_id}/tasks",
                )
                outcome = self.idempotency.run_atomic(
                    idem_scope, idempotency_key, _idem_task_payload(parsed), _execute
                )
                body = outcome.body
                if not isinstance(body, dict):
                    raise LegalUnavailable
                return (
                    ResourceSnapshot(body=body, etag=format_etag(body["version"])),
                    outcome.replayed,
                )
            with transaction.atomic():
                _, body = _execute()
                return ResourceSnapshot(body=body, etag=format_etag(body["version"])), False
        except (OperationalError, InterfaceError, DatabaseError) as error:
            raise LegalUnavailable from error

    def update_task(
        self,
        actor,
        workspace_id: UUID,
        task_id: UUID,
        raw_payload: object,
        *,
        expected_etag: str | None,
        request_id: str | UUID,
    ) -> ResourceSnapshot:
        context = self._authorize(actor, workspace_id, write=True, lock=False)
        self._admit("write", context, workspace_id, actor.source)
        expected_version = require_expected_version(expected_etag)
        parsed = validate_task_patch(raw_payload)
        parsed_request_id = UUID(str(request_id))
        try:
            with transaction.atomic():
                locked = self._authorize(actor, workspace_id, write=True, lock=True)
                # Preserve global lock order: Workspace -> Case -> CaseTask
                task_preview = get_scoped_task(workspace_id, task_id, locked.scope, lock=False)
                case = lock_scoped_case(workspace_id, task_preview.case_id, locked.scope)
                task = (
                    CaseTask.objects.select_for_update()
                    .select_related("case")
                    .filter(pk=task_id, workspace_id=workspace_id, case_id=case.pk)
                    .first()
                )
                if task is None:
                    raise LegalNotFound
                if task.version != expected_version:
                    raise LegalPreconditionFailed
                if not can_edit_task(task.status):
                    raise InvalidTaskTransition
                if "assignee_account_id" in parsed:
                    _validate_assignee(
                        workspace_id,
                        parsed["assignee_account_id"],
                        case.branch_id,
                        case.department_id,
                    )
                now = monotonic_now(self.clock(), task.updated_at)
                for field in ("title", "description", "priority", "due_at", "assignee_account_id"):
                    if field in parsed:
                        setattr(task, field, parsed[field])
                task.version += 1
                task.updated_at = now
                task.save(
                    update_fields=[
                        "title",
                        "description",
                        "priority",
                        "due_at",
                        "assignee_account_id",
                        "version",
                        "updated_at",
                    ]
                )
                record_legal_audit(
                    workspace_id,
                    locked.actor_id,
                    action=CASE_TASK_UPDATED,
                    occurred_at=now,
                    metadata=_task_audit_metadata(task, locked.actor_type),
                    request_id=parsed_request_id,
                )
                record_legal_task_event(
                    workspace_id=workspace_id,
                    event_type="case_task.updated",
                    task_id=task.pk,
                    case_id=case.pk,
                    status=task.status,
                    priority=task.priority,
                    version=task.version,
                    updated_at=now,
                    request_id=parsed_request_id,
                    actor_type=locked.actor_type,
                    actor_id=locked.actor_id,
                    assignee_account_id=task.assignee_account_id,
                    due_at=task.due_at,
                    branch_id=case.branch_id,
                    department_id=case.department_id,
                )
                return snapshot_for_task(task)
        except (OperationalError, InterfaceError, DatabaseError) as error:
            raise LegalUnavailable from error

    def transition_task(
        self,
        actor,
        workspace_id: UUID,
        task_id: UUID,
        action: str,
        *,
        expected_etag: str | None,
        idempotency_key: str | None,
        request_id: str | UUID,
    ) -> tuple[ResourceSnapshot, bool]:
        context = self._authorize(actor, workspace_id, write=True, lock=False)
        self._admit("write", context, workspace_id, actor.source)
        expected_version = require_expected_version(expected_etag)
        parsed_request_id = UUID(str(request_id))

        def _execute():
            locked = self._authorize(actor, workspace_id, write=True, lock=True)
            task_preview = get_scoped_task(workspace_id, task_id, locked.scope, lock=False)
            case = lock_scoped_case(workspace_id, task_preview.case_id, locked.scope)
            task = (
                CaseTask.objects.select_for_update()
                .select_related("case")
                .filter(pk=task_id, workspace_id=workspace_id, case_id=case.pk)
                .first()
            )
            if task is None:
                raise LegalNotFound
            if task.version != expected_version:
                raise LegalPreconditionFailed
            previous_status = task.status
            new_status = next_task_status(task.status, action)
            now = monotonic_now(self.clock(), task.updated_at)
            task.status = new_status
            if action == "complete":
                task.completed_at = now
            task.version += 1
            task.updated_at = now
            task.save(update_fields=["status", "completed_at", "version", "updated_at"])
            audit_map = {
                "start": CASE_TASK_UPDATED,
                "complete": CASE_TASK_COMPLETED,
                "cancel": CASE_TASK_CANCELLED,
            }
            event_map = {
                "start": "case_task.updated",
                "complete": "case_task.completed",
                "cancel": "case_task.cancelled",
            }
            record_legal_audit(
                workspace_id,
                locked.actor_id,
                action=audit_map[action],
                occurred_at=now,
                metadata=_task_audit_metadata(
                    task, locked.actor_type, previous_status=previous_status
                ),
                request_id=parsed_request_id,
            )
            record_legal_task_event(
                workspace_id=workspace_id,
                event_type=event_map[action],
                task_id=task.pk,
                case_id=case.pk,
                status=task.status,
                priority=task.priority,
                version=task.version,
                updated_at=now,
                request_id=parsed_request_id,
                actor_type=locked.actor_type,
                actor_id=locked.actor_id,
                assignee_account_id=task.assignee_account_id,
                due_at=task.due_at,
                branch_id=case.branch_id,
                department_id=case.department_id,
                previous_status=previous_status,
            )
            return 200, snapshot_for_task(task).body

        try:
            if idempotency_key is not None:
                idem_scope = IdempotencyScope(
                    workspace_id=workspace_id,
                    caller_type=context.actor_type,
                    caller_id=context.actor_id,
                    operation=f"legal.case_task.{action}",
                    method="POST",
                    route=f"/v1/case_tasks/{task_id}/{action}",
                )
                outcome = self.idempotency.run_atomic(
                    idem_scope,
                    idempotency_key,
                    {"task_id": str(task_id), "action": action, "version": expected_version},
                    _execute,
                )
                body = outcome.body
                if not isinstance(body, dict):
                    raise LegalUnavailable
                return (
                    ResourceSnapshot(body=body, etag=format_etag(body["version"])),
                    outcome.replayed,
                )
            with transaction.atomic():
                _, body = _execute()
                return ResourceSnapshot(body=body, etag=format_etag(body["version"])), False
        except (OperationalError, InterfaceError, DatabaseError) as error:
            raise LegalUnavailable from error
