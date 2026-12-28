from uuid import UUID

from django.db.models import Exists, OuterRef, Q

from apps.legal.application.case_selectors import get_scoped_case, scope_digest, utc_iso
from apps.legal.application.ports import CursorPage, LegalActorContext, ResourceSnapshot
from apps.legal.domain.case_validation import format_etag
from apps.legal.domain.errors import InvalidLegalInput, LegalNotFound
from apps.legal.models import CaseDocument, CaseDocumentAccess
from modora.api.pagination import SignedCursorCodec

_DOC_CURSOR = SignedCursorCodec("legal.documents.cursor.v1")


def serialize_document(doc: CaseDocument) -> dict:
    """Serialize document metadata — NEVER exposes storage_key."""
    return {
        "id": str(doc.pk),
        "case_id": str(doc.case_id),
        "title": doc.title,
        "filename": doc.filename,
        "content_type": doc.content_type,
        "size_bytes": doc.size_bytes,
        "sha256_digest": doc.sha256_digest,
        "visibility": doc.visibility,
        "status": doc.status,
        "uploaded_by_account_id": (
            str(doc.uploaded_by_account_id) if doc.uploaded_by_account_id is not None else None
        ),
        "version": doc.version,
        "archived_at": utc_iso(doc.archived_at),
        "created_at": utc_iso(doc.created_at),
        "updated_at": utc_iso(doc.updated_at),
    }


def serialize_grant(grant: CaseDocumentAccess) -> dict:
    return {
        "id": str(grant.pk),
        "document_id": str(grant.document_id),
        "account_id": str(grant.account_id),
        "permission": grant.permission,
        "granted_by_account_id": str(grant.granted_by_account_id),
        "created_at": utc_iso(grant.created_at),
    }


def snapshot_for_document(doc: CaseDocument) -> ResourceSnapshot:
    return ResourceSnapshot(body=serialize_document(doc), etag=format_etag(doc.version))


def is_owner_session(context: LegalActorContext) -> bool:
    return context.actor_type == "member" and context.scope.role == "owner"


def visible_documents_queryset(
    workspace_id: UUID,
    case_id: UUID,
    context: LegalActorContext,
):
    query = CaseDocument.objects.filter(workspace_id=workspace_id, case_id=case_id)
    if is_owner_session(context):
        return query
    if context.actor_type == "api_credential" or context.account_id is None:
        return query.filter(visibility="case_team")
    active_grant = CaseDocumentAccess.objects.filter(
        workspace_id=workspace_id,
        document_id=OuterRef("pk"),
        account_id=context.account_id,
        revoked_at__isnull=True,
    )
    return query.filter(Q(visibility="case_team") | Exists(active_grant))


def list_case_documents(
    workspace_id: UUID,
    case_id: UUID,
    context: LegalActorContext,
    *,
    limit: int = 20,
    cursor: str | None = None,
    filters: dict | None = None,
) -> CursorPage:
    get_scoped_case(workspace_id, case_id, context.scope)
    active_filters = dict(filters or {})
    query = visible_documents_queryset(workspace_id, case_id, context)
    if "status" in active_filters:
        query = query.filter(status=active_filters["status"])

    digest = scope_digest(
        workspace_id,
        context.actor_type,
        context.actor_id,
        context.scope,
        active_filters,
        extra=str(case_id),
    )
    if cursor is not None:
        try:
            direction, anchor_ts, anchor_id = _DOC_CURSOR.decode(cursor, digest)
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
        next_cursor = _DOC_CURSOR.encode(digest, "next", last.created_at, last.pk)
    return CursorPage(items=[serialize_document(row) for row in rows], next_cursor=next_cursor)


def get_case_document_in_scope(
    workspace_id: UUID,
    case_id: UUID,
    document_id: UUID,
    *,
    lock: bool = False,
) -> CaseDocument:
    query = CaseDocument.objects.filter(pk=document_id, workspace_id=workspace_id, case_id=case_id)
    if lock:
        query = query.select_for_update()
    doc = query.first()
    if doc is None:
        raise LegalNotFound
    return doc


def list_active_document_grants(workspace_id: UUID, document_id: UUID) -> list[dict]:
    rows = list(
        CaseDocumentAccess.objects.filter(
            workspace_id=workspace_id,
            document_id=document_id,
            revoked_at__isnull=True,
        ).order_by("created_at", "id")
    )
    return [serialize_grant(row) for row in rows]
