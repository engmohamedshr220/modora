from collections.abc import Iterable
from uuid import UUID, uuid4

from django.db import DatabaseError, IntegrityError, InterfaceError, OperationalError, transaction
from django.utils import timezone

from apps.identity.application.ports import DependencyUnavailable
from apps.integrations.application.events import record_legal_document_event
from apps.integrations.application.idempotency import IdempotencyScope, IdempotencyService
from apps.legal.application.authority import LegalAuthority
from apps.legal.application.case_selectors import get_scoped_case, lock_scoped_case
from apps.legal.application.case_service import monotonic_now, require_expected_version
from apps.legal.application.document_selectors import (
    get_case_document_in_scope,
    is_owner_session,
    list_active_document_grants,
    list_case_documents,
    serialize_grant,
    snapshot_for_document,
)
from apps.legal.application.ports import (
    CursorPage,
    DocumentDownloadPayload,
    DocumentStoragePort,
    LegalActorContext,
    LegalAdmissionPort,
    ResourceSnapshot,
)
from apps.legal.domain.case_validation import format_etag
from apps.legal.domain.document_validation import (
    build_content_disposition,
    build_storage_key,
    validate_document_file_metadata,
    validate_document_grant,
    validate_document_patch,
    validate_document_upload_fields,
)
from apps.legal.domain.errors import (
    DocumentPayloadTooLarge,
    InvalidCaseTransition,
    InvalidDocumentTransition,
    InvalidLegalInput,
    LegalNotFound,
    LegalPermissionDenied,
    LegalPreconditionFailed,
    LegalRateLimited,
    LegalUnavailable,
)
from apps.legal.domain.transitions import DOCUMENT_STATUSES, can_edit_case, next_document_status
from apps.legal.models import CaseDocument, CaseDocumentAccess
from apps.workspaces.application.audit import record_legal_audit
from apps.workspaces.application.legal_members import (
    get_active_legal_member,
    legal_member_covers_scope,
)
from apps.workspaces.application.ports import Unavailable as WorkspaceUnavailable
from apps.workspaces.domain.audit import (
    CASE_DOCUMENT_ACCESS_GRANTED,
    CASE_DOCUMENT_ACCESS_REVOKED,
    CASE_DOCUMENT_ARCHIVED,
    CASE_DOCUMENT_UPDATED,
    CASE_DOCUMENT_UPLOADED,
)


def _doc_audit_metadata(doc: CaseDocument, actor_type: str, **extra) -> dict:
    """Strictly PII-free and filename/storage_key-free document audit metadata."""
    meta = {
        "case_id": str(doc.case_id),
        "document_id": str(doc.pk),
        "visibility": doc.visibility,
        "status": doc.status,
        "version": doc.version,
        "actor_type": actor_type,
    }
    meta.update(extra)
    return meta


class DocumentService:
    def __init__(
        self,
        authority: LegalAuthority,
        admission: LegalAdmissionPort,
        storage: DocumentStoragePort,
        idempotency: IdempotencyService,
        *,
        max_bytes: int,
        clock=None,
    ):
        self.authority = authority
        self.admission = admission
        self.storage = storage
        self.idempotency = idempotency
        self.max_bytes = max_bytes
        self.clock = clock or timezone.now

    def _admit(self, action: str, context, workspace_id: UUID, source: str) -> None:
        decision = self.admission.admit(
            action, context.actor_type, context.actor_id, workspace_id, source
        )
        if not decision.allowed:
            raise LegalRateLimited(decision.retry_after)

    def _authorize(self, actor, workspace_id: UUID, *, write: bool, lock: bool):
        try:
            return self.authority.authorize_documents(actor, workspace_id, write=write, lock=lock)
        except (DependencyUnavailable, WorkspaceUnavailable) as error:
            raise LegalUnavailable from error

    def _require_document_access(
        self,
        workspace_id: UUID,
        doc: CaseDocument,
        context: LegalActorContext,
        *,
        require_manage: bool = False,
        require_explicit_grant_for_manage: bool = False,
        lock: bool = False,
    ) -> None:
        if context.actor_type == "api_credential":
            if doc.visibility == "restricted" or require_explicit_grant_for_manage:
                raise LegalPermissionDenied
            return
        if is_owner_session(context):
            return
        if context.account_id is None:
            raise LegalPermissionDenied
        if doc.visibility == "case_team" and not require_explicit_grant_for_manage:
            return
        query = CaseDocumentAccess.objects.filter(
            workspace_id=workspace_id,
            document_id=doc.pk,
            account_id=context.account_id,
            revoked_at__isnull=True,
        )
        if lock:
            query = query.select_for_update()
        grant = query.first()
        if grant is None:
            raise LegalPermissionDenied
        if require_manage and grant.permission != "manage":
            raise LegalPermissionDenied

    def list_documents(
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
        cleaned = dict(filters or {})
        if "status" in cleaned and cleaned["status"] not in DOCUMENT_STATUSES:
            raise InvalidLegalInput([("status", "invalid")])
        try:
            return list_case_documents(
                workspace_id,
                case_id,
                context,
                limit=limit,
                cursor=cursor,
                filters=cleaned,
            )
        except (OperationalError, InterfaceError, DatabaseError) as error:
            raise LegalUnavailable from error

    def upload_document(
        self,
        actor,
        workspace_id: UUID,
        case_id: UUID,
        *,
        raw_title: object,
        raw_visibility: object,
        raw_filename: object,
        raw_content_type: object,
        declared_size: int | None,
        chunks: Iterable[bytes],
        idempotency_key: str | None,
        request_id: str | UUID,
    ) -> tuple[ResourceSnapshot, bool]:
        context = self._authorize(actor, workspace_id, write=True, lock=False)
        self._admit("upload", context, workspace_id, actor.source)

        title, visibility = validate_document_upload_fields(raw_title, raw_visibility)
        if context.actor_type == "api_credential" and visibility == "restricted":
            raise LegalPermissionDenied
        filename, content_type = validate_document_file_metadata(raw_filename, raw_content_type)
        if declared_size is not None and declared_size > self.max_bytes:
            raise DocumentPayloadTooLarge
        if declared_size is not None and declared_size < 1:
            raise InvalidLegalInput([("file", "invalid")])

        # Non-atomic pre-check so unauthorized/archived uploads never touch disk.
        try:
            case_preview = get_scoped_case(workspace_id, case_id, context.scope)
        except (OperationalError, InterfaceError, DatabaseError) as error:
            raise LegalUnavailable from error
        if not can_edit_case(case_preview.status):
            raise InvalidCaseTransition

        parsed_request_id = UUID(str(request_id))
        storage_key = build_storage_key(workspace_id, case_id, uuid4())

        # Lock-free streaming write BEFORE transaction.atomic().
        size_bytes, sha256_digest = self.storage.write_stream(
            storage_key, chunks, max_bytes=self.max_bytes
        )

        payload_fp = {
            "case_id": str(case_id),
            "title": title,
            "visibility": visibility,
            "filename": filename,
            "content_type": content_type,
            "size_bytes": size_bytes,
            "sha256_digest": sha256_digest,
        }

        def _execute():
            locked = self._authorize(actor, workspace_id, write=True, lock=True)
            if locked.actor_type == "api_credential" and visibility == "restricted":
                raise LegalPermissionDenied
            case = lock_scoped_case(workspace_id, case_id, locked.scope)
            if not can_edit_case(case.status):
                raise InvalidCaseTransition
            now = self.clock()
            doc = CaseDocument.objects.create(
                workspace_id=workspace_id,
                case=case,
                title=title,
                filename=filename,
                content_type=content_type,
                size_bytes=size_bytes,
                sha256_digest=sha256_digest,
                visibility=visibility,
                uploaded_by_account_id=locked.account_id,
                storage_key=storage_key,
                status="active",
                version=1,
                archived_at=None,
                created_at=now,
                updated_at=now,
            )
            # Non-owner session uploader auto-receives manage grant so they can manage/revoke.
            if (
                locked.actor_type == "member"
                and not is_owner_session(locked)
                and locked.account_id is not None
            ):
                CaseDocumentAccess.objects.create(
                    workspace_id=workspace_id,
                    document=doc,
                    account_id=locked.account_id,
                    permission="manage",
                    granted_by_account_id=locked.account_id,
                    created_at=now,
                    revoked_at=None,
                )
            record_legal_audit(
                workspace_id,
                locked.actor_id,
                action=CASE_DOCUMENT_UPLOADED,
                occurred_at=now,
                metadata=_doc_audit_metadata(doc, locked.actor_type),
                request_id=parsed_request_id,
            )
            record_legal_document_event(
                workspace_id=workspace_id,
                event_type="case_document.uploaded",
                document_id=doc.pk,
                case_id=case.pk,
                visibility=doc.visibility,
                status=doc.status,
                version=doc.version,
                updated_at=now,
                request_id=parsed_request_id,
                actor_type=locked.actor_type,
                actor_id=locked.actor_id,
                branch_id=case.branch_id,
                department_id=case.department_id,
            )
            return 201, snapshot_for_document(doc).body

        replayed = False
        try:
            if idempotency_key is not None:
                idem_scope = IdempotencyScope(
                    workspace_id=workspace_id,
                    caller_type=context.actor_type,
                    caller_id=context.actor_id,
                    operation="legal.case_document.upload",
                    method="POST",
                    route=f"/v1/cases/{case_id}/documents",
                )
                outcome = self.idempotency.run_atomic(
                    idem_scope, idempotency_key, payload_fp, _execute
                )
                replayed = outcome.replayed
                body = outcome.body
            else:
                with transaction.atomic():
                    _, body = _execute()
        except (OperationalError, InterfaceError, DatabaseError) as error:
            self.storage.delete(storage_key)
            raise LegalUnavailable from error
        except Exception:
            self.storage.delete(storage_key)
            raise

        if replayed:
            # Clean up duplicate file written prior to idempotency hit.
            self.storage.delete(storage_key)
        if not isinstance(body, dict):
            raise LegalUnavailable
        return ResourceSnapshot(body=body, etag=format_etag(body["version"])), replayed

    def get_document(
        self, actor, workspace_id: UUID, case_id: UUID, document_id: UUID
    ) -> ResourceSnapshot:
        context = self._authorize(actor, workspace_id, write=False, lock=False)
        self._admit("read", context, workspace_id, actor.source)
        try:
            get_scoped_case(workspace_id, case_id, context.scope)
            doc = get_case_document_in_scope(workspace_id, case_id, document_id, lock=False)
            self._require_document_access(workspace_id, doc, context, require_manage=False)
            return snapshot_for_document(doc)
        except (OperationalError, InterfaceError, DatabaseError) as error:
            raise LegalUnavailable from error

    def download_document(
        self, actor, workspace_id: UUID, case_id: UUID, document_id: UUID
    ) -> DocumentDownloadPayload:
        context = self._authorize(actor, workspace_id, write=False, lock=False)
        self._admit("download", context, workspace_id, actor.source)
        try:
            get_scoped_case(workspace_id, case_id, context.scope)
            doc = get_case_document_in_scope(workspace_id, case_id, document_id, lock=False)
            self._require_document_access(workspace_id, doc, context, require_manage=False)
            if doc.status == "archived":
                raise InvalidDocumentTransition
        except (OperationalError, InterfaceError, DatabaseError) as error:
            raise LegalUnavailable from error
        stream = self.storage.open_stream(doc.storage_key)
        return DocumentDownloadPayload(
            stream=stream,
            content_type=doc.content_type,
            filename=doc.filename,
            content_disposition=build_content_disposition(doc.filename),
            size_bytes=stream.size_bytes,
        )

    def update_document(
        self,
        actor,
        workspace_id: UUID,
        case_id: UUID,
        document_id: UUID,
        raw_payload: object,
        *,
        expected_etag: str | None,
        request_id: str | UUID,
    ) -> ResourceSnapshot:
        context = self._authorize(actor, workspace_id, write=True, lock=False)
        self._admit("write", context, workspace_id, actor.source)
        expected_version = require_expected_version(expected_etag)
        parsed = validate_document_patch(raw_payload)
        if context.actor_type == "api_credential" and parsed.get("visibility") == "restricted":
            raise LegalPermissionDenied
        parsed_request_id = UUID(str(request_id))
        try:
            with transaction.atomic():
                locked = self._authorize(actor, workspace_id, write=True, lock=True)
                if (
                    locked.actor_type == "api_credential"
                    and parsed.get("visibility") == "restricted"
                ):
                    raise LegalPermissionDenied
                case = lock_scoped_case(workspace_id, case_id, locked.scope)
                doc = get_case_document_in_scope(workspace_id, case_id, document_id, lock=True)
                self._require_document_access(
                    workspace_id, doc, locked, require_manage=True, lock=True
                )
                if doc.version != expected_version:
                    raise LegalPreconditionFailed
                if doc.status != "active":
                    raise InvalidDocumentTransition
                now = monotonic_now(self.clock(), doc.updated_at)
                if "title" in parsed:
                    doc.title = parsed["title"]
                if "visibility" in parsed:
                    if (
                        parsed["visibility"] == "restricted"
                        and doc.visibility == "case_team"
                        and locked.actor_type == "member"
                        and not is_owner_session(locked)
                        and locked.account_id is not None
                    ):
                        # Ensure non-owner who restricts a team doc keeps manage access.
                        active = (
                            CaseDocumentAccess.objects.select_for_update()
                            .filter(
                                workspace_id=workspace_id,
                                document_id=doc.pk,
                                account_id=locked.account_id,
                                revoked_at__isnull=True,
                            )
                            .first()
                        )
                        if active is None:
                            CaseDocumentAccess.objects.create(
                                workspace_id=workspace_id,
                                document=doc,
                                account_id=locked.account_id,
                                permission="manage",
                                granted_by_account_id=locked.account_id,
                                created_at=now,
                                revoked_at=None,
                            )
                        elif active.permission != "manage":
                            active.permission = "manage"
                            active.save(update_fields=["permission"])
                    doc.visibility = parsed["visibility"]
                doc.version += 1
                doc.updated_at = now
                doc.save(update_fields=["title", "visibility", "version", "updated_at"])
                record_legal_audit(
                    workspace_id,
                    locked.actor_id,
                    action=CASE_DOCUMENT_UPDATED,
                    occurred_at=now,
                    metadata=_doc_audit_metadata(doc, locked.actor_type),
                    request_id=parsed_request_id,
                )
                record_legal_document_event(
                    workspace_id=workspace_id,
                    event_type="case_document.updated",
                    document_id=doc.pk,
                    case_id=case.pk,
                    visibility=doc.visibility,
                    status=doc.status,
                    version=doc.version,
                    updated_at=now,
                    request_id=parsed_request_id,
                    actor_type=locked.actor_type,
                    actor_id=locked.actor_id,
                    branch_id=case.branch_id,
                    department_id=case.department_id,
                )
                return snapshot_for_document(doc)
        except (OperationalError, InterfaceError, DatabaseError) as error:
            raise LegalUnavailable from error

    def archive_document(
        self,
        actor,
        workspace_id: UUID,
        case_id: UUID,
        document_id: UUID,
        *,
        expected_etag: str | None,
        request_id: str | UUID,
    ) -> ResourceSnapshot:
        context = self._authorize(actor, workspace_id, write=True, lock=False)
        self._admit("write", context, workspace_id, actor.source)
        expected_version = require_expected_version(expected_etag)
        parsed_request_id = UUID(str(request_id))
        try:
            with transaction.atomic():
                locked = self._authorize(actor, workspace_id, write=True, lock=True)
                case = lock_scoped_case(workspace_id, case_id, locked.scope)
                doc = get_case_document_in_scope(workspace_id, case_id, document_id, lock=True)
                self._require_document_access(
                    workspace_id, doc, locked, require_manage=True, lock=True
                )
                if doc.version != expected_version:
                    raise LegalPreconditionFailed
                previous_status = doc.status
                doc.status = next_document_status(doc.status, "archive")
                now = monotonic_now(self.clock(), doc.updated_at)
                doc.archived_at = now
                doc.version += 1
                doc.updated_at = now
                doc.save(update_fields=["status", "archived_at", "version", "updated_at"])
                record_legal_audit(
                    workspace_id,
                    locked.actor_id,
                    action=CASE_DOCUMENT_ARCHIVED,
                    occurred_at=now,
                    metadata=_doc_audit_metadata(
                        doc, locked.actor_type, previous_status=previous_status
                    ),
                    request_id=parsed_request_id,
                )
                record_legal_document_event(
                    workspace_id=workspace_id,
                    event_type="case_document.archived",
                    document_id=doc.pk,
                    case_id=case.pk,
                    visibility=doc.visibility,
                    status=doc.status,
                    version=doc.version,
                    updated_at=now,
                    request_id=parsed_request_id,
                    actor_type=locked.actor_type,
                    actor_id=locked.actor_id,
                    branch_id=case.branch_id,
                    department_id=case.department_id,
                    previous_status=previous_status,
                )
                return snapshot_for_document(doc)
        except (OperationalError, InterfaceError, DatabaseError) as error:
            raise LegalUnavailable from error

    def list_grants(
        self, actor, workspace_id: UUID, case_id: UUID, document_id: UUID
    ) -> list[dict]:
        context = self._authorize(actor, workspace_id, write=False, lock=False)
        self._admit("read", context, workspace_id, actor.source)
        if context.actor_type == "api_credential":
            raise LegalPermissionDenied
        try:
            get_scoped_case(workspace_id, case_id, context.scope)
            doc = get_case_document_in_scope(workspace_id, case_id, document_id, lock=False)
            self._require_document_access(
                workspace_id,
                doc,
                context,
                require_manage=True,
                require_explicit_grant_for_manage=True,
            )
            return list_active_document_grants(workspace_id, doc.pk)
        except (OperationalError, InterfaceError, DatabaseError) as error:
            raise LegalUnavailable from error

    def create_grant(
        self,
        actor,
        workspace_id: UUID,
        case_id: UUID,
        document_id: UUID,
        raw_payload: object,
        *,
        request_id: str | UUID,
    ) -> dict:
        context = self._authorize(actor, workspace_id, write=True, lock=False)
        self._admit("write", context, workspace_id, actor.source)
        if context.actor_type == "api_credential":
            raise LegalPermissionDenied
        target_account_id, permission = validate_document_grant(raw_payload)
        parsed_request_id = UUID(str(request_id))
        try:
            with transaction.atomic():
                locked = self._authorize(actor, workspace_id, write=True, lock=True)
                if locked.actor_type == "api_credential" or locked.account_id is None:
                    raise LegalPermissionDenied
                case = lock_scoped_case(workspace_id, case_id, locked.scope)
                doc = get_case_document_in_scope(workspace_id, case_id, document_id, lock=True)
                self._require_document_access(
                    workspace_id,
                    doc,
                    locked,
                    require_manage=True,
                    require_explicit_grant_for_manage=True,
                    lock=True,
                )
                if doc.status != "active":
                    raise InvalidDocumentTransition
                member = get_active_legal_member(workspace_id, target_account_id)
                if member is None or not legal_member_covers_scope(
                    member, case.branch_id, case.department_id
                ):
                    raise InvalidLegalInput([("account_id", "invalid")])
                now = self.clock()
                try:
                    with transaction.atomic():
                        grant = CaseDocumentAccess.objects.create(
                            workspace_id=workspace_id,
                            document=doc,
                            account_id=target_account_id,
                            permission=permission,
                            granted_by_account_id=locked.account_id,
                            created_at=now,
                            revoked_at=None,
                        )
                except IntegrityError as error:
                    raise InvalidDocumentTransition from error
                record_legal_audit(
                    workspace_id,
                    locked.actor_id,
                    action=CASE_DOCUMENT_ACCESS_GRANTED,
                    occurred_at=now,
                    metadata=_doc_audit_metadata(
                        doc,
                        locked.actor_type,
                        grant_id=str(grant.pk),
                        permission=grant.permission,
                    ),
                    request_id=parsed_request_id,
                )
                record_legal_document_event(
                    workspace_id=workspace_id,
                    event_type="case_document.access_granted",
                    document_id=doc.pk,
                    case_id=case.pk,
                    visibility=doc.visibility,
                    status=doc.status,
                    version=doc.version,
                    updated_at=now,
                    request_id=parsed_request_id,
                    actor_type=locked.actor_type,
                    actor_id=locked.actor_id,
                    target_account_id=grant.account_id,
                    permission=grant.permission,
                    branch_id=case.branch_id,
                    department_id=case.department_id,
                )
                return serialize_grant(grant)
        except (OperationalError, InterfaceError, DatabaseError) as error:
            raise LegalUnavailable from error

    def revoke_grant(
        self,
        actor,
        workspace_id: UUID,
        case_id: UUID,
        document_id: UUID,
        grant_id: UUID,
        *,
        request_id: str | UUID,
    ) -> None:
        context = self._authorize(actor, workspace_id, write=True, lock=False)
        self._admit("write", context, workspace_id, actor.source)
        if context.actor_type == "api_credential":
            raise LegalPermissionDenied
        parsed_request_id = UUID(str(request_id))
        try:
            with transaction.atomic():
                locked = self._authorize(actor, workspace_id, write=True, lock=True)
                if locked.actor_type == "api_credential":
                    raise LegalPermissionDenied
                case = lock_scoped_case(workspace_id, case_id, locked.scope)
                doc = get_case_document_in_scope(workspace_id, case_id, document_id, lock=True)
                self._require_document_access(
                    workspace_id,
                    doc,
                    locked,
                    require_manage=True,
                    require_explicit_grant_for_manage=True,
                    lock=True,
                )
                grant = (
                    CaseDocumentAccess.objects.select_for_update()
                    .filter(
                        pk=grant_id,
                        workspace_id=workspace_id,
                        document_id=doc.pk,
                        revoked_at__isnull=True,
                    )
                    .first()
                )
                if grant is None:
                    raise LegalNotFound
                now = monotonic_now(self.clock(), grant.created_at)
                grant.revoked_at = now
                grant.save(update_fields=["revoked_at"])
                record_legal_audit(
                    workspace_id,
                    locked.actor_id,
                    action=CASE_DOCUMENT_ACCESS_REVOKED,
                    occurred_at=now,
                    metadata=_doc_audit_metadata(
                        doc,
                        locked.actor_type,
                        grant_id=str(grant.pk),
                        permission=grant.permission,
                    ),
                    request_id=parsed_request_id,
                )
                record_legal_document_event(
                    workspace_id=workspace_id,
                    event_type="case_document.access_revoked",
                    document_id=doc.pk,
                    case_id=case.pk,
                    visibility=doc.visibility,
                    status=doc.status,
                    version=doc.version,
                    updated_at=now,
                    request_id=parsed_request_id,
                    actor_type=locked.actor_type,
                    actor_id=locked.actor_id,
                    target_account_id=grant.account_id,
                    permission=grant.permission,
                    branch_id=case.branch_id,
                    department_id=case.department_id,
                )
        except (OperationalError, InterfaceError, DatabaseError) as error:
            raise LegalUnavailable from error
