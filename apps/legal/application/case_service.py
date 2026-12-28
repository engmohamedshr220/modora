from datetime import UTC, timedelta
from uuid import UUID

from django.db import DatabaseError, IntegrityError, InterfaceError, OperationalError, transaction
from django.utils import timezone

from apps.customers.application.legal_customers import get_active_legal_customer
from apps.identity.application.ports import DependencyUnavailable
from apps.integrations.application.events import record_legal_case_event
from apps.integrations.application.idempotency import IdempotencyScope, IdempotencyService
from apps.legal.application.authority import LegalAuthority
from apps.legal.application.case_selectors import (
    get_scoped_case,
    list_case_parties,
    list_scoped_cases,
    lock_scoped_case,
    serialize_party,
    snapshot_for_case,
)
from apps.legal.application.ports import CursorPage, LegalAdmissionPort, ResourceSnapshot
from apps.legal.domain.case_validation import (
    format_case_number,
    format_etag,
    parse_etag,
    validate_case_create,
    validate_case_patch,
    validate_party_create,
    validate_party_patch,
)
from apps.legal.domain.errors import (
    InvalidCaseTransition,
    InvalidLegalInput,
    LegalNotFound,
    LegalPermissionDenied,
    LegalPreconditionFailed,
    LegalPreconditionRequired,
    LegalRateLimited,
    LegalUnavailable,
)
from apps.legal.domain.transitions import CASE_STATUSES, can_edit_case, next_case_status
from apps.legal.models import Case, CaseParty, CaseSequence
from apps.workspaces.application.audit import record_legal_audit
from apps.workspaces.application.legal_members import (
    get_active_legal_member,
    legal_member_covers_scope,
)
from apps.workspaces.application.permissions import scope_allows_target, validate_active_org_scope
from apps.workspaces.application.ports import Unavailable as WorkspaceUnavailable
from apps.workspaces.domain.audit import (
    CASE_ARCHIVED,
    CASE_CREATED,
    CASE_PARTY_ADDED,
    CASE_PARTY_REMOVED,
    CASE_PARTY_UPDATED,
    CASE_STATUS_CHANGED,
    CASE_UPDATED,
)


def monotonic_now(now, previous):
    return max(now, previous + timedelta(microseconds=1))


def require_expected_version(raw_etag: str | None) -> int:
    if raw_etag is None or not str(raw_etag).strip():
        raise LegalPreconditionRequired
    return parse_etag(raw_etag)


def _lock_case_sequence(workspace_id: UUID, now) -> CaseSequence:
    try:
        with transaction.atomic():
            seq = CaseSequence.objects.select_for_update().filter(workspace_id=workspace_id).first()
            if seq is None:
                seq = CaseSequence.objects.create(
                    workspace_id=workspace_id,
                    next_number=1,
                    updated_at=now,
                )
    except IntegrityError:
        seq = CaseSequence.objects.select_for_update().get(workspace_id=workspace_id)
    return seq


def _advance_case_sequence(seq: CaseSequence, now) -> str:
    assigned = seq.next_number
    seq.next_number = assigned + 1
    seq.updated_at = monotonic_now(now, seq.updated_at)
    seq.save(update_fields=["next_number", "updated_at"])
    return format_case_number(now.astimezone(UTC).year, assigned)


def _validate_case_org_scope(workspace_id: UUID, scope, branch_id, department_id) -> None:
    if department_id is not None and branch_id is None:
        raise InvalidLegalInput([("department_id", "invalid")])
    if not scope_allows_target(scope, branch_id=branch_id, department_id=department_id):
        raise LegalPermissionDenied
    if not validate_active_org_scope(workspace_id, branch_id, department_id):
        raise InvalidLegalInput([("branch_id", "invalid")])


def _validate_lead_member(workspace_id: UUID, account_id: UUID | None, branch_id, department_id):
    if account_id is None:
        return
    member = get_active_legal_member(workspace_id, account_id)
    if member is None or not legal_member_covers_scope(member, branch_id, department_id):
        raise InvalidLegalInput([("lead_account_id", "invalid")])


def _case_audit_metadata(case: Case, actor_type: str, **extra) -> dict:
    meta = {
        "case_id": str(case.pk),
        "case_number": case.case_number,
        "status": case.status,
        "version": case.version,
        "actor_type": actor_type,
    }
    meta.update(extra)
    return meta


def _party_audit_metadata(case: Case, party: CaseParty, actor_type: str) -> dict:
    return {
        "case_id": str(case.pk),
        "case_number": case.case_number,
        "status": case.status,
        "version": case.version,
        "party_id": str(party.pk),
        "party_role": party.party_role,
        "actor_type": actor_type,
    }


def _idem_payload(data: dict) -> dict:
    out = {}
    for key, value in data.items():
        if isinstance(value, UUID):
            out[key] = str(value)
        else:
            out[key] = value
    return out


class CaseService:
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
            return self.authority.authorize_cases(actor, workspace_id, write=write, lock=lock)
        except (DependencyUnavailable, WorkspaceUnavailable) as error:
            raise LegalUnavailable from error

    def list_cases(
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
        cleaned = dict(filters or {})
        if "status" in cleaned and cleaned["status"] not in CASE_STATUSES:
            raise InvalidLegalInput([("status", "invalid")])
        try:
            return list_scoped_cases(
                workspace_id,
                context.actor_type,
                context.actor_id,
                context.scope,
                limit=limit,
                cursor=cursor,
                filters=cleaned,
            )
        except (OperationalError, InterfaceError, DatabaseError) as error:
            raise LegalUnavailable from error

    def get_case(self, actor, workspace_id: UUID, case_id: UUID) -> ResourceSnapshot:
        context = self._authorize(actor, workspace_id, write=False, lock=False)
        self._admit("read", context, workspace_id, actor.source)
        try:
            case = get_scoped_case(workspace_id, case_id, context.scope)
            return snapshot_for_case(case)
        except (OperationalError, InterfaceError, DatabaseError) as error:
            raise LegalUnavailable from error

    def create_case(
        self,
        actor,
        workspace_id: UUID,
        raw_payload: object,
        *,
        idempotency_key: str | None,
        request_id: str | UUID,
    ) -> tuple[ResourceSnapshot, bool]:
        context = self._authorize(actor, workspace_id, write=True, lock=False)
        self._admit("write", context, workspace_id, actor.source)
        if not idempotency_key or not str(idempotency_key).strip():
            raise InvalidLegalInput([("idempotency_key", "required")])
        parsed = validate_case_create(raw_payload)
        parsed_request_id = UUID(str(request_id))
        idem_scope = IdempotencyScope(
            workspace_id=workspace_id,
            caller_type=context.actor_type,
            caller_id=context.actor_id,
            operation="legal.case.create",
            method="POST",
            route="/v1/cases",
        )

        def _execute():
            locked = self._authorize(actor, workspace_id, write=True, lock=True)
            _validate_case_org_scope(
                workspace_id, locked.scope, parsed["branch_id"], parsed["department_id"]
            )
            _validate_lead_member(
                workspace_id,
                parsed["lead_account_id"],
                parsed["branch_id"],
                parsed["department_id"],
            )
            now = self.clock()
            seq = _lock_case_sequence(workspace_id, now)
            case_number = _advance_case_sequence(seq, now)
            case = Case.objects.create(
                workspace_id=workspace_id,
                case_number=case_number,
                title=parsed["title"],
                case_type=parsed["case_type"],
                status="open",
                summary=parsed["summary"],
                branch_id=parsed["branch_id"],
                department_id=parsed["department_id"],
                lead_account_id=parsed["lead_account_id"],
                opened_at=now,
                closed_at=None,
                version=1,
                created_at=now,
                updated_at=now,
            )
            record_legal_audit(
                workspace_id,
                locked.actor_id,
                action=CASE_CREATED,
                occurred_at=now,
                metadata=_case_audit_metadata(case, locked.actor_type),
                request_id=parsed_request_id,
            )
            record_legal_case_event(
                workspace_id=workspace_id,
                event_type="case.created",
                case_id=case.pk,
                status=case.status,
                version=case.version,
                updated_at=now,
                request_id=parsed_request_id,
                actor_type=locked.actor_type,
                actor_id=locked.actor_id,
                branch_id=case.branch_id,
                department_id=case.department_id,
                lead_account_id=case.lead_account_id,
            )
            snap = snapshot_for_case(case)
            return 201, snap.body

        try:
            outcome = self.idempotency.run_atomic(
                idem_scope, idempotency_key, _idem_payload(parsed), _execute
            )
        except (OperationalError, InterfaceError, DatabaseError) as error:
            raise LegalUnavailable from error
        body = outcome.body
        if not isinstance(body, dict):
            raise LegalUnavailable
        return ResourceSnapshot(body=body, etag=format_etag(body["version"])), outcome.replayed

    def update_case(
        self,
        actor,
        workspace_id: UUID,
        case_id: UUID,
        raw_payload: object,
        *,
        expected_etag: str | None,
        request_id: str | UUID,
    ) -> ResourceSnapshot:
        context = self._authorize(actor, workspace_id, write=True, lock=False)
        self._admit("write", context, workspace_id, actor.source)
        expected_version = require_expected_version(expected_etag)
        parsed = validate_case_patch(raw_payload)
        parsed_request_id = UUID(str(request_id))
        try:
            with transaction.atomic():
                locked = self._authorize(actor, workspace_id, write=True, lock=True)
                case = lock_scoped_case(workspace_id, case_id, locked.scope)
                if case.version != expected_version:
                    raise LegalPreconditionFailed
                if not can_edit_case(case.status):
                    raise InvalidCaseTransition
                branch_id = parsed.get("branch_id", case.branch_id)
                department_id = parsed.get("department_id", case.department_id)
                lead_account_id = parsed.get("lead_account_id", case.lead_account_id)
                _validate_case_org_scope(workspace_id, locked.scope, branch_id, department_id)
                _validate_lead_member(workspace_id, lead_account_id, branch_id, department_id)

                now = monotonic_now(self.clock(), case.updated_at)
                if "title" in parsed:
                    case.title = parsed["title"]
                if "case_type" in parsed:
                    case.case_type = parsed["case_type"]
                if "summary" in parsed:
                    case.summary = parsed["summary"]
                case.branch_id = branch_id
                case.department_id = department_id
                case.lead_account_id = lead_account_id
                case.version += 1
                case.updated_at = now
                case.save(
                    update_fields=[
                        "title",
                        "case_type",
                        "summary",
                        "branch_id",
                        "department_id",
                        "lead_account_id",
                        "version",
                        "updated_at",
                    ]
                )
                record_legal_audit(
                    workspace_id,
                    locked.actor_id,
                    action=CASE_UPDATED,
                    occurred_at=now,
                    metadata=_case_audit_metadata(case, locked.actor_type),
                    request_id=parsed_request_id,
                )
                record_legal_case_event(
                    workspace_id=workspace_id,
                    event_type="case.updated",
                    case_id=case.pk,
                    status=case.status,
                    version=case.version,
                    updated_at=now,
                    request_id=parsed_request_id,
                    actor_type=locked.actor_type,
                    actor_id=locked.actor_id,
                    branch_id=case.branch_id,
                    department_id=case.department_id,
                    lead_account_id=case.lead_account_id,
                )
                return snapshot_for_case(case)
        except (OperationalError, InterfaceError, DatabaseError) as error:
            raise LegalUnavailable from error

    def transition_case(
        self,
        actor,
        workspace_id: UUID,
        case_id: UUID,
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
            case = lock_scoped_case(workspace_id, case_id, locked.scope)
            if case.version != expected_version:
                raise LegalPreconditionFailed
            previous_status = case.status
            new_status = next_case_status(case.status, action)
            now = monotonic_now(self.clock(), case.updated_at)
            case.status = new_status
            if action == "close":
                case.closed_at = now
            elif action == "reopen":
                case.closed_at = None
            case.version += 1
            case.updated_at = now
            case.save(update_fields=["status", "closed_at", "version", "updated_at"])
            audit_action = CASE_ARCHIVED if action == "archive" else CASE_STATUS_CHANGED
            event_type = "case.archived" if action == "archive" else "case.status_changed"
            record_legal_audit(
                workspace_id,
                locked.actor_id,
                action=audit_action,
                occurred_at=now,
                metadata=_case_audit_metadata(
                    case, locked.actor_type, previous_status=previous_status
                ),
                request_id=parsed_request_id,
            )
            record_legal_case_event(
                workspace_id=workspace_id,
                event_type=event_type,
                case_id=case.pk,
                status=case.status,
                version=case.version,
                updated_at=now,
                request_id=parsed_request_id,
                actor_type=locked.actor_type,
                actor_id=locked.actor_id,
                branch_id=case.branch_id,
                department_id=case.department_id,
                lead_account_id=case.lead_account_id,
                previous_status=previous_status,
            )
            snap = snapshot_for_case(case)
            return 200, snap.body

        try:
            if idempotency_key is not None:
                idem_scope = IdempotencyScope(
                    workspace_id=workspace_id,
                    caller_type=context.actor_type,
                    caller_id=context.actor_id,
                    operation=f"legal.case.{action}",
                    method="POST",
                    route=f"/v1/cases/{case_id}/{action}",
                )
                outcome = self.idempotency.run_atomic(
                    idem_scope,
                    idempotency_key,
                    {"case_id": str(case_id), "action": action, "version": expected_version},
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

    def list_parties(self, actor, workspace_id: UUID, case_id: UUID) -> list[dict]:
        context = self._authorize(actor, workspace_id, write=False, lock=False)
        self._admit("read", context, workspace_id, actor.source)
        try:
            return list_case_parties(workspace_id, case_id, context.scope)
        except (OperationalError, InterfaceError, DatabaseError) as error:
            raise LegalUnavailable from error

    def add_party(
        self,
        actor,
        workspace_id: UUID,
        case_id: UUID,
        raw_payload: object,
        *,
        idempotency_key: str | None,
        request_id: str | UUID,
    ) -> tuple[dict, bool]:
        context = self._authorize(actor, workspace_id, write=True, lock=False)
        self._admit("write", context, workspace_id, actor.source)
        parsed = validate_party_create(raw_payload)
        parsed_request_id = UUID(str(request_id))

        def _execute():
            locked = self._authorize(actor, workspace_id, write=True, lock=True)
            case = lock_scoped_case(workspace_id, case_id, locked.scope)
            if not can_edit_case(case.status):
                raise InvalidCaseTransition
            if parsed["customer_id"] is not None:
                customer = get_active_legal_customer(workspace_id, parsed["customer_id"])
                if customer is None:
                    raise InvalidLegalInput([("customer_id", "invalid")])
            now = self.clock()
            party = CaseParty.objects.create(
                workspace_id=workspace_id,
                case=case,
                party_role=parsed["party_role"],
                display_name=parsed["display_name"],
                customer_id=parsed["customer_id"],
                contact_email=parsed["contact_email"],
                contact_phone=parsed["contact_phone"],
                created_at=now,
                updated_at=now,
            )
            record_legal_audit(
                workspace_id,
                locked.actor_id,
                action=CASE_PARTY_ADDED,
                occurred_at=now,
                metadata=_party_audit_metadata(case, party, locked.actor_type),
                request_id=parsed_request_id,
            )
            record_legal_case_event(
                workspace_id=workspace_id,
                event_type="case_party.added",
                case_id=case.pk,
                status=case.status,
                version=case.version,
                updated_at=now,
                request_id=parsed_request_id,
                actor_type=locked.actor_type,
                actor_id=locked.actor_id,
                party_id=party.pk,
                party_role=party.party_role,
                branch_id=case.branch_id,
                department_id=case.department_id,
                lead_account_id=case.lead_account_id,
            )
            return 201, serialize_party(party)

        try:
            if idempotency_key is not None:
                idem_scope = IdempotencyScope(
                    workspace_id=workspace_id,
                    caller_type=context.actor_type,
                    caller_id=context.actor_id,
                    operation="legal.case_party.add",
                    method="POST",
                    route=f"/v1/cases/{case_id}/parties",
                )
                outcome = self.idempotency.run_atomic(
                    idem_scope, idempotency_key, _idem_payload(parsed), _execute
                )
                body = outcome.body
                if not isinstance(body, dict):
                    raise LegalUnavailable
                return body, outcome.replayed
            with transaction.atomic():
                _, body = _execute()
                return body, False
        except (OperationalError, InterfaceError, DatabaseError) as error:
            raise LegalUnavailable from error

    def update_party(
        self,
        actor,
        workspace_id: UUID,
        case_id: UUID,
        party_id: UUID,
        raw_payload: object,
        *,
        request_id: str | UUID,
    ) -> dict:
        context = self._authorize(actor, workspace_id, write=True, lock=False)
        self._admit("write", context, workspace_id, actor.source)
        parsed = validate_party_patch(raw_payload)
        parsed_request_id = UUID(str(request_id))
        try:
            with transaction.atomic():
                locked = self._authorize(actor, workspace_id, write=True, lock=True)
                case = lock_scoped_case(workspace_id, case_id, locked.scope)
                if not can_edit_case(case.status):
                    raise InvalidCaseTransition
                party = (
                    CaseParty.objects.select_for_update()
                    .filter(pk=party_id, workspace_id=workspace_id, case_id=case.pk)
                    .first()
                )
                if party is None:
                    raise LegalNotFound
                if "customer_id" in parsed and parsed["customer_id"] is not None:
                    customer = get_active_legal_customer(workspace_id, parsed["customer_id"])
                    if customer is None:
                        raise InvalidLegalInput([("customer_id", "invalid")])
                now = monotonic_now(self.clock(), party.updated_at)
                for field in (
                    "party_role",
                    "display_name",
                    "customer_id",
                    "contact_email",
                    "contact_phone",
                ):
                    if field in parsed:
                        setattr(party, field, parsed[field])
                party.updated_at = now
                party.save(
                    update_fields=[
                        "party_role",
                        "display_name",
                        "customer_id",
                        "contact_email",
                        "contact_phone",
                        "updated_at",
                    ]
                )
                record_legal_audit(
                    workspace_id,
                    locked.actor_id,
                    action=CASE_PARTY_UPDATED,
                    occurred_at=now,
                    metadata=_party_audit_metadata(case, party, locked.actor_type),
                    request_id=parsed_request_id,
                )
                record_legal_case_event(
                    workspace_id=workspace_id,
                    event_type="case_party.updated",
                    case_id=case.pk,
                    status=case.status,
                    version=case.version,
                    updated_at=now,
                    request_id=parsed_request_id,
                    actor_type=locked.actor_type,
                    actor_id=locked.actor_id,
                    party_id=party.pk,
                    party_role=party.party_role,
                    branch_id=case.branch_id,
                    department_id=case.department_id,
                    lead_account_id=case.lead_account_id,
                )
                return serialize_party(party)
        except (OperationalError, InterfaceError, DatabaseError) as error:
            raise LegalUnavailable from error

    def remove_party(
        self,
        actor,
        workspace_id: UUID,
        case_id: UUID,
        party_id: UUID,
        *,
        request_id: str | UUID,
    ) -> None:
        context = self._authorize(actor, workspace_id, write=True, lock=False)
        self._admit("write", context, workspace_id, actor.source)
        parsed_request_id = UUID(str(request_id))
        try:
            with transaction.atomic():
                locked = self._authorize(actor, workspace_id, write=True, lock=True)
                case = lock_scoped_case(workspace_id, case_id, locked.scope)
                if not can_edit_case(case.status):
                    raise InvalidCaseTransition
                party = (
                    CaseParty.objects.select_for_update()
                    .filter(pk=party_id, workspace_id=workspace_id, case_id=case.pk)
                    .first()
                )
                if party is None:
                    raise LegalNotFound
                now = self.clock()
                metadata = _party_audit_metadata(case, party, locked.actor_type)
                party_uuid = party.pk
                party_role = party.party_role
                party.delete()
                record_legal_audit(
                    workspace_id,
                    locked.actor_id,
                    action=CASE_PARTY_REMOVED,
                    occurred_at=now,
                    metadata=metadata,
                    request_id=parsed_request_id,
                )
                record_legal_case_event(
                    workspace_id=workspace_id,
                    event_type="case_party.removed",
                    case_id=case.pk,
                    status=case.status,
                    version=case.version,
                    updated_at=now,
                    request_id=parsed_request_id,
                    actor_type=locked.actor_type,
                    actor_id=locked.actor_id,
                    party_id=party_uuid,
                    party_role=party_role,
                    branch_id=case.branch_id,
                    department_id=case.department_id,
                    lead_account_id=case.lead_account_id,
                )
        except (OperationalError, InterfaceError, DatabaseError) as error:
            raise LegalUnavailable from error
