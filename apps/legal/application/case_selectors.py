from datetime import UTC
from hashlib import sha256
from uuid import UUID

from django.db.models import Q

from apps.legal.application.ports import CursorPage, ResourceSnapshot
from apps.legal.domain.case_validation import format_etag
from apps.legal.domain.errors import InvalidLegalInput, LegalNotFound
from apps.legal.models import Case, CaseParty
from apps.workspaces.application.permissions import ActorScope
from modora.api.pagination import SignedCursorCodec

_CASE_CURSOR = SignedCursorCodec("legal.cases.cursor.v1")


def utc_iso(value) -> str | None:
    if value is None:
        return None
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def serialize_case(case: Case) -> dict:
    return {
        "id": str(case.pk),
        "case_number": case.case_number,
        "title": case.title,
        "case_type": case.case_type,
        "status": case.status,
        "summary": case.summary,
        "branch_id": str(case.branch_id) if case.branch_id is not None else None,
        "department_id": str(case.department_id) if case.department_id is not None else None,
        "lead_account_id": str(case.lead_account_id) if case.lead_account_id is not None else None,
        "opened_at": utc_iso(case.opened_at),
        "closed_at": utc_iso(case.closed_at),
        "version": case.version,
        "created_at": utc_iso(case.created_at),
        "updated_at": utc_iso(case.updated_at),
    }


def serialize_party(party: CaseParty) -> dict:
    return {
        "id": str(party.pk),
        "case_id": str(party.case_id),
        "party_role": party.party_role,
        "display_name": party.display_name,
        "customer_id": str(party.customer_id) if party.customer_id is not None else None,
        "contact_email": party.contact_email,
        "contact_phone": party.contact_phone,
        "created_at": utc_iso(party.created_at),
        "updated_at": utc_iso(party.updated_at),
    }


def snapshot_for_case(case: Case) -> ResourceSnapshot:
    return ResourceSnapshot(body=serialize_case(case), etag=format_etag(case.version))


def scope_digest(
    workspace_id: UUID,
    actor_type: str,
    actor_id: UUID,
    scope: ActorScope,
    filters: dict,
    extra: str = "",
) -> str:
    raw = ":".join(
        (
            str(workspace_id),
            actor_type,
            str(actor_id),
            str(scope.branch_id),
            str(scope.department_id),
            extra,
            repr(sorted((k, str(v)) for k, v in filters.items())),
        )
    )
    return sha256(raw.encode("utf-8")).hexdigest()


def visible_cases_queryset(workspace_id: UUID, scope: ActorScope):
    query = Case.objects.filter(workspace_id=workspace_id)
    if not scope.is_workspace_wide:
        if scope.branch_id is None:
            return query.none()
        query = query.filter(branch_id=scope.branch_id)
        if scope.department_id is not None:
            query = query.filter(department_id=scope.department_id)
    return query


def get_scoped_case(workspace_id: UUID, case_id: UUID, scope: ActorScope) -> Case:
    case = visible_cases_queryset(workspace_id, scope).filter(pk=case_id).first()
    if case is None:
        raise LegalNotFound
    return case


def lock_scoped_case(workspace_id: UUID, case_id: UUID, scope: ActorScope) -> Case:
    case = (
        visible_cases_queryset(workspace_id, scope).select_for_update().filter(pk=case_id).first()
    )
    if case is None:
        raise LegalNotFound
    return case


def list_scoped_cases(
    workspace_id: UUID,
    actor_type: str,
    actor_id: UUID,
    scope: ActorScope,
    *,
    limit: int = 20,
    cursor: str | None = None,
    filters: dict | None = None,
) -> CursorPage:
    active_filters = dict(filters or {})
    query = visible_cases_queryset(workspace_id, scope)
    if "status" in active_filters:
        query = query.filter(status=active_filters["status"])
    if "case_type" in active_filters:
        query = query.filter(case_type=active_filters["case_type"])
    if "lead_account_id" in active_filters:
        query = query.filter(lead_account_id=active_filters["lead_account_id"])

    digest = scope_digest(workspace_id, actor_type, actor_id, scope, active_filters)
    if cursor is not None:
        try:
            direction, anchor_ts, anchor_id = _CASE_CURSOR.decode(cursor, digest)
        except ValueError as error:
            raise InvalidLegalInput([("cursor", "invalid")]) from error
        if direction != "next":
            raise InvalidLegalInput([("cursor", "invalid")])
        query = query.filter(
            Q(created_at__lt=anchor_ts) | Q(created_at=anchor_ts, id__lt=anchor_id)
        )

    rows = list(query.order_by("-created_at", "-id")[: limit + 1])
    has_next = len(rows) > limit
    rows = rows[:limit]
    next_cursor = None
    if has_next and rows:
        last = rows[-1]
        next_cursor = _CASE_CURSOR.encode(digest, "next", last.created_at, last.pk)
    return CursorPage(items=[serialize_case(row) for row in rows], next_cursor=next_cursor)


def list_case_parties(workspace_id: UUID, case_id: UUID, scope: ActorScope) -> list[dict]:
    get_scoped_case(workspace_id, case_id, scope)
    rows = list(
        CaseParty.objects.filter(workspace_id=workspace_id, case_id=case_id).order_by(
            "created_at", "id"
        )
    )
    return [serialize_party(row) for row in rows]
