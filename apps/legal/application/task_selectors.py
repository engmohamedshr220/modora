import base64
import json
from datetime import datetime
from uuid import UUID

from django.core import signing
from django.db.models import F, Q

from apps.legal.application.case_selectors import get_scoped_case, scope_digest, utc_iso
from apps.legal.application.ports import CursorPage, ResourceSnapshot
from apps.legal.domain.case_validation import format_etag
from apps.legal.domain.errors import InvalidLegalInput, LegalNotFound
from apps.legal.domain.transitions import TASK_OPEN_STATUSES
from apps.legal.models import CaseTask
from apps.workspaces.application.permissions import ActorScope
from modora.api.pagination import MAX_CURSOR_LENGTH

_TASK_CURSOR_SIGNER = signing.Signer(salt="legal.tasks.cursor.v1")


def _encode_task_cursor(
    digest: str,
    due_at: datetime | None,
    created_at: datetime,
    task_id: UUID,
) -> str:
    payload = [
        digest,
        due_at is not None,
        due_at.isoformat() if due_at is not None else None,
        created_at.isoformat(),
        str(task_id),
    ]
    signed = _TASK_CURSOR_SIGNER.sign(json.dumps(payload, separators=(",", ":")))
    return base64.urlsafe_b64encode(signed.encode("ascii")).decode("ascii")


def _decode_task_cursor(
    cursor: str,
    expected_digest: str,
) -> tuple[bool, datetime | None, datetime, UUID]:
    try:
        if not isinstance(cursor, str) or len(cursor) > MAX_CURSOR_LENGTH:
            raise ValueError
        unsigned = _TASK_CURSOR_SIGNER.unsign(
            base64.urlsafe_b64decode(cursor.encode("ascii")).decode("ascii")
        )
        digest, has_due, raw_due, raw_created, raw_id = json.loads(unsigned)
        if digest != expected_digest or not isinstance(has_due, bool):
            raise ValueError
        due_at: datetime | None = None
        if has_due:
            if not isinstance(raw_due, str):
                raise ValueError
            due_at = datetime.fromisoformat(raw_due)
            if due_at.tzinfo is None:
                raise ValueError
        elif raw_due is not None:
            raise ValueError
        created_at = datetime.fromisoformat(raw_created)
        task_id = UUID(raw_id)
        if created_at.tzinfo is None or str(task_id) != raw_id:
            raise ValueError
        return has_due, due_at, created_at, task_id
    except (ValueError, TypeError, signing.BadSignature) as error:
        raise InvalidLegalInput([("cursor", "invalid")]) from error


def serialize_task(task: CaseTask) -> dict:
    return {
        "id": str(task.pk),
        "case_id": str(task.case_id),
        "case_number": task.case.case_number,
        "title": task.title,
        "description": task.description,
        "priority": task.priority,
        "status": task.status,
        "due_at": utc_iso(task.due_at),
        "assignee_account_id": (
            str(task.assignee_account_id) if task.assignee_account_id is not None else None
        ),
        "completed_at": utc_iso(task.completed_at),
        "version": task.version,
        "created_at": utc_iso(task.created_at),
        "updated_at": utc_iso(task.updated_at),
    }


def snapshot_for_task(task: CaseTask) -> ResourceSnapshot:
    return ResourceSnapshot(body=serialize_task(task), etag=format_etag(task.version))


def visible_tasks_queryset(workspace_id: UUID, scope: ActorScope):
    query = CaseTask.objects.select_related("case").filter(workspace_id=workspace_id)
    if not scope.is_workspace_wide:
        if scope.branch_id is None:
            return query.none()
        query = query.filter(case__branch_id=scope.branch_id)
        if scope.department_id is not None:
            query = query.filter(case__department_id=scope.department_id)
    return query


def get_scoped_task(
    workspace_id: UUID, task_id: UUID, scope: ActorScope, *, lock: bool = False
) -> CaseTask:
    query = visible_tasks_queryset(workspace_id, scope).filter(pk=task_id)
    if lock:
        query = query.select_for_update(of=("self", "case"))
    task = query.first()
    if task is None:
        raise LegalNotFound
    return task


def list_tasks_page(
    workspace_id: UUID,
    actor_type: str,
    actor_id: UUID,
    scope: ActorScope,
    *,
    case_id: UUID | None = None,
    limit: int = 20,
    cursor: str | None = None,
    filters: dict | None = None,
    now: datetime | None = None,
    account_id: UUID | None = None,
) -> CursorPage:
    if case_id is not None:
        get_scoped_case(workspace_id, case_id, scope)
    active_filters = dict(filters or {})
    query = visible_tasks_queryset(workspace_id, scope)
    if case_id is not None:
        query = query.filter(case_id=case_id)
    if "status" in active_filters:
        query = query.filter(status=active_filters["status"])
    if "priority" in active_filters:
        query = query.filter(priority=active_filters["priority"])
    if active_filters.get("assigned_to_me") is True:
        query = query.filter(assignee_account_id=account_id)
    if "due_before" in active_filters:
        query = query.filter(due_at__lte=active_filters["due_before"])
    if active_filters.get("overdue") is True:
        query = query.filter(status__in=TASK_OPEN_STATUSES, due_at__lt=now)

    digest = scope_digest(
        workspace_id,
        actor_type,
        actor_id,
        scope,
        active_filters,
        extra=str(case_id) if case_id is not None else "",
    )
    if cursor is not None:
        has_due, anchor_due, anchor_created, anchor_id = _decode_task_cursor(cursor, digest)
        if has_due and anchor_due is not None:
            query = query.filter(
                Q(due_at__gt=anchor_due)
                | Q(due_at=anchor_due, created_at__gt=anchor_created)
                | Q(due_at=anchor_due, created_at=anchor_created, id__gt=anchor_id)
                | Q(due_at__isnull=True)
            )
        else:
            query = query.filter(
                Q(due_at__isnull=True, created_at__gt=anchor_created)
                | Q(due_at__isnull=True, created_at=anchor_created, id__gt=anchor_id)
            )

    rows = list(query.order_by(F("due_at").asc(nulls_last=True), "created_at", "id")[: limit + 1])
    has_next = len(rows) > limit
    rows = rows[:limit]
    next_cursor = None
    if has_next and rows:
        last = rows[-1]
        next_cursor = _encode_task_cursor(digest, last.due_at, last.created_at, last.pk)
    return CursorPage(items=[serialize_task(row) for row in rows], next_cursor=next_cursor)
