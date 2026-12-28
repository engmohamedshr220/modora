from datetime import UTC, timedelta
from uuid import UUID

from django.db import DatabaseError, IntegrityError, InterfaceError, OperationalError, transaction
from django.utils import timezone

from apps.billing.application.authority import BillingAuthority
from apps.billing.application.ports import BillingAdmissionPort, BillingPage, BillingSnapshot
from apps.billing.application.selectors import (
    get_scoped_billing_record,
    list_scoped_billing_records,
    snapshot_for_record,
    visible_billing_queryset,
)
from apps.billing.domain.calculations import (
    calculate_record_totals,
    format_etag,
    format_invoice_number,
    parse_etag,
    validate_create_payload,
    validate_patch_payload,
)
from apps.billing.domain.errors import (
    BillingPermissionDenied,
    BillingPreconditionRequired,
    BillingRateLimited,
    BillingRecordNotFound,
    BillingUnavailable,
    InvalidBillingInput,
    InvalidBillingTransition,
    StaleBillingVersion,
)
from apps.billing.domain.models import LineItemInput
from apps.billing.domain.transitions import (
    BILLING_STATUSES,
    RECORD_TYPES,
    can_apply_credit_note,
    can_edit_draft,
    can_issue,
    can_void,
)
from apps.billing.models import BillingLineItem, BillingRecord, BillingSequence
from apps.identity.application.ports import DependencyUnavailable
from apps.integrations.application.events import record_billing_record_event
from apps.integrations.application.idempotency import IdempotencyScope, IdempotencyService
from apps.workspaces.application.audit import record_billing_audit
from apps.workspaces.application.permissions import (
    scope_allows_target,
    validate_active_org_scope,
)
from apps.workspaces.application.ports import Unavailable as WorkspaceUnavailable
from apps.workspaces.domain.audit import (
    BILLING_RECORD_CREATED,
    BILLING_RECORD_ISSUED,
    BILLING_RECORD_UPDATED,
    BILLING_RECORD_VOIDED,
)


def _monotonic(now, previous):
    return max(now, previous + timedelta(microseconds=1))


def _audit_metadata(record: BillingRecord, actor_type: str, **extra) -> dict:
    metadata = {
        "id": str(record.pk),
        "record_type": record.record_type,
        "invoice_number": record.invoice_number,
        "status": record.status,
        "currency": record.currency,
        "total_minor": record.total_minor,
        "paid_minor": record.paid_minor,
        "version": record.version,
        "actor_type": actor_type,
    }
    metadata.update(extra)
    return metadata


def _next_invoice_number(workspace_id: UUID, record_type: str, now) -> str:
    try:
        with transaction.atomic():
            seq = (
                BillingSequence.objects.select_for_update()
                .filter(workspace_id=workspace_id)
                .first()
            )
            if seq is None:
                seq = BillingSequence.objects.create(
                    workspace_id=workspace_id,
                    next_number=1,
                    updated_at=now,
                )
    except IntegrityError:
        seq = BillingSequence.objects.select_for_update().get(workspace_id=workspace_id)

    assigned = seq.next_number
    seq.next_number = assigned + 1
    seq.updated_at = _monotonic(now, seq.updated_at)
    seq.save(update_fields=["next_number", "updated_at"])
    return format_invoice_number(record_type, now.astimezone(UTC).year, assigned)


def _validate_reference_record(
    workspace_id: UUID,
    scope,
    *,
    record_type: str,
    currency: str,
    reference_record_id: UUID | None,
) -> None:
    if reference_record_id is None:
        return
    if record_type != "credit_note":
        raise InvalidBillingInput([("reference_record_id", "invalid")])
    original = visible_billing_queryset(workspace_id, scope).filter(pk=reference_record_id).first()
    if original is None:
        raise BillingRecordNotFound
    if not can_apply_credit_note(original.status):
        raise InvalidBillingTransition("Credit note requires an issued billing record.")
    if original.currency != currency:
        raise InvalidBillingInput([("currency", "invalid")])


def _require_expected_version(expected_etag: str | None) -> int:
    if expected_etag is None or not str(expected_etag).strip():
        raise BillingPreconditionRequired
    return parse_etag(expected_etag)


class BillingService:
    def __init__(
        self,
        authority: BillingAuthority,
        admission: BillingAdmissionPort,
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
            raise BillingRateLimited(decision.retry_after)

    def _handle_db_error(self, error: Exception) -> None:
        raise BillingUnavailable from error

    def list_records(
        self,
        actor,
        workspace_id: UUID,
        *,
        limit: int = 25,
        cursor: str | None = None,
        filters: dict | None = None,
    ) -> BillingPage:
        try:
            context = self.authority.authorize(actor, workspace_id, write=False, lock=False)
        except (DependencyUnavailable, WorkspaceUnavailable) as error:
            raise BillingUnavailable from error
        self._admit("read", context, workspace_id, actor.source)

        cleaned = dict(filters or {})
        if "status" in cleaned and cleaned["status"] not in BILLING_STATUSES:
            raise InvalidBillingInput([("status", "invalid")])
        if "record_type" in cleaned and cleaned["record_type"] not in RECORD_TYPES:
            raise InvalidBillingInput([("record_type", "invalid")])
        try:
            return list_scoped_billing_records(
                workspace_id,
                context.actor_type,
                context.actor_id,
                context.scope,
                limit=limit,
                cursor=cursor,
                filters=cleaned,
            )
        except (OperationalError, InterfaceError, DatabaseError) as error:
            self._handle_db_error(error)

    def get_record(self, actor, workspace_id: UUID, record_id: UUID) -> BillingSnapshot:
        try:
            context = self.authority.authorize(actor, workspace_id, write=False, lock=False)
        except (DependencyUnavailable, WorkspaceUnavailable) as error:
            raise BillingUnavailable from error
        self._admit("read", context, workspace_id, actor.source)
        try:
            record = get_scoped_billing_record(workspace_id, record_id, context.scope)
            return snapshot_for_record(record)
        except (OperationalError, InterfaceError, DatabaseError) as error:
            self._handle_db_error(error)

    def create_record(
        self,
        actor,
        workspace_id: UUID,
        raw_payload: object,
        *,
        idempotency_key: str | None,
        request_id: str | UUID,
    ) -> tuple[BillingSnapshot, bool]:
        try:
            context = self.authority.authorize(actor, workspace_id, write=True, lock=False)
        except (DependencyUnavailable, WorkspaceUnavailable) as error:
            raise BillingUnavailable from error
        self._admit("write", context, workspace_id, actor.source)

        parsed = validate_create_payload(raw_payload)
        parsed_request_id = UUID(str(request_id))
        scope = IdempotencyScope(
            workspace_id=workspace_id,
            caller_type=context.actor_type,
            caller_id=context.actor_id,
            operation="billing.record.create",
            method="POST",
            route="/v1/billing_records",
        )

        def _action():
            locked = self.authority.authorize(actor, workspace_id, write=True, lock=True)
            branch_id = parsed["branch_id"]
            department_id = parsed["department_id"]
            if branch_id is None and not locked.scope.is_workspace_wide:
                branch_id = locked.scope.branch_id
                department_id = locked.scope.department_id
            if not scope_allows_target(
                locked.scope, branch_id=branch_id, department_id=department_id
            ):
                raise BillingPermissionDenied
            if not validate_active_org_scope(workspace_id, branch_id, department_id):
                raise InvalidBillingInput([("branch_id", "invalid")])
            _validate_reference_record(
                workspace_id,
                locked.scope,
                record_type=parsed["record_type"],
                currency=parsed["currency"],
                reference_record_id=parsed["reference_record_id"],
            )
            now = self.clock()
            totals = parsed["totals"]
            record = BillingRecord.objects.create(
                workspace_id=workspace_id,
                record_type=parsed["record_type"],
                invoice_number=None,
                status="draft",
                currency=parsed["currency"],
                title_en=parsed["title_en"],
                title_ar=parsed["title_ar"],
                subtotal_minor=totals.subtotal_minor,
                tax_minor=totals.tax_minor,
                discount_minor=totals.discount_minor,
                total_minor=totals.total_minor,
                paid_minor=0,
                refunded_minor=0,
                customer_id=parsed["customer_id"],
                branch_id=branch_id,
                department_id=department_id,
                payable_ref_type=parsed["payable_ref_type"],
                payable_ref_id=parsed["payable_ref_id"],
                reference_record_id=parsed["reference_record_id"],
                due_at=parsed["due_at"],
                version=1,
                created_at=now,
                updated_at=now,
            )
            BillingLineItem.objects.bulk_create(
                [
                    BillingLineItem(
                        billing_record=record,
                        description=item.description,
                        description_ar=item.description_ar,
                        quantity=item.quantity,
                        unit_amount_minor=item.unit_amount_minor,
                        line_total_minor=item.line_total_minor,
                        sort_order=item.sort_order,
                    )
                    for item in totals.line_items
                ]
            )
            record_billing_audit(
                workspace_id,
                locked.actor_id,
                action=BILLING_RECORD_CREATED,
                occurred_at=now,
                metadata=_audit_metadata(record, locked.actor_type),
                request_id=parsed_request_id,
            )
            loaded = BillingRecord.objects.prefetch_related("line_items").filter(pk=record.pk).get()
            snap = snapshot_for_record(loaded)
            return 201, snap.body

        try:
            outcome = self.idempotency.run_atomic(scope, idempotency_key, raw_payload, _action)
        except (
            DependencyUnavailable,
            WorkspaceUnavailable,
            OperationalError,
            InterfaceError,
        ) as err:
            self._handle_db_error(err)
        return BillingSnapshot(
            body=outcome.body, etag=format_etag(outcome.body["version"])
        ), outcome.replayed

    def update_draft(
        self,
        actor,
        workspace_id: UUID,
        record_id: UUID,
        raw_payload: object,
        *,
        expected_etag: str | None,
        request_id: str | UUID,
    ) -> BillingSnapshot:
        try:
            context = self.authority.authorize(actor, workspace_id, write=True, lock=False)
        except (DependencyUnavailable, WorkspaceUnavailable) as error:
            raise BillingUnavailable from error
        self._admit("write", context, workspace_id, actor.source)

        expected_version = _require_expected_version(expected_etag)
        parsed = validate_patch_payload(raw_payload)
        parsed_request_id = UUID(str(request_id))

        try:
            with transaction.atomic():
                locked = self.authority.authorize(actor, workspace_id, write=True, lock=True)
                record = (
                    visible_billing_queryset(workspace_id, locked.scope)
                    .select_for_update()
                    .filter(pk=record_id)
                    .first()
                )
                if record is None:
                    raise BillingRecordNotFound
                if not can_edit_draft(record.status):
                    raise InvalidBillingTransition("Only draft billing records can be edited.")
                if record.version != expected_version:
                    raise StaleBillingVersion

                if "reference_record_id" in parsed:
                    _validate_reference_record(
                        workspace_id,
                        locked.scope,
                        record_type=record.record_type,
                        currency=record.currency,
                        reference_record_id=parsed["reference_record_id"],
                    )
                    record.reference_record_id = parsed["reference_record_id"]

                for field in (
                    "title_en",
                    "title_ar",
                    "customer_id",
                    "payable_ref_type",
                    "payable_ref_id",
                    "due_at",
                ):
                    if field in parsed:
                        setattr(record, field, parsed[field])

                tax_minor = parsed.get("tax_minor", record.tax_minor)
                discount_minor = parsed.get("discount_minor", record.discount_minor)

                if "line_items" in parsed:
                    line_items = parsed["line_items"]
                else:
                    existing_items = list(record.line_items.all().order_by("sort_order", "id"))
                    line_items = [
                        LineItemInput(
                            description=item.description,
                            description_ar=item.description_ar,
                            quantity=item.quantity,
                            unit_amount_minor=item.unit_amount_minor,
                            sort_order=item.sort_order,
                        )
                        for item in existing_items
                    ]

                totals = calculate_record_totals(
                    line_items,
                    tax_minor=tax_minor,
                    discount_minor=discount_minor,
                )
                now = _monotonic(self.clock(), record.updated_at)
                record.subtotal_minor = totals.subtotal_minor
                record.tax_minor = totals.tax_minor
                record.discount_minor = totals.discount_minor
                record.total_minor = totals.total_minor
                record.version += 1
                record.updated_at = now
                record.save()

                if "line_items" in parsed:
                    record.line_items.all().delete()
                    BillingLineItem.objects.bulk_create(
                        [
                            BillingLineItem(
                                billing_record=record,
                                description=item.description,
                                description_ar=item.description_ar,
                                quantity=item.quantity,
                                unit_amount_minor=item.unit_amount_minor,
                                line_total_minor=item.line_total_minor,
                                sort_order=item.sort_order,
                            )
                            for item in totals.line_items
                        ]
                    )

                record_billing_audit(
                    workspace_id,
                    locked.actor_id,
                    action=BILLING_RECORD_UPDATED,
                    occurred_at=now,
                    metadata=_audit_metadata(
                        record,
                        locked.actor_type,
                        changed_fields=sorted(parsed.keys()),
                    ),
                    request_id=parsed_request_id,
                )
                loaded = (
                    BillingRecord.objects.prefetch_related("line_items").filter(pk=record.pk).get()
                )
                return snapshot_for_record(loaded)
        except (
            DependencyUnavailable,
            WorkspaceUnavailable,
            OperationalError,
            InterfaceError,
        ) as err:
            self._handle_db_error(err)

    def issue_record(
        self,
        actor,
        workspace_id: UUID,
        record_id: UUID,
        *,
        expected_etag: str | None,
        idempotency_key: str | None,
        request_id: str | UUID,
    ) -> tuple[BillingSnapshot, bool]:
        try:
            context = self.authority.authorize(actor, workspace_id, write=True, lock=False)
        except (DependencyUnavailable, WorkspaceUnavailable) as error:
            raise BillingUnavailable from error
        self._admit("write", context, workspace_id, actor.source)

        expected_version = _require_expected_version(expected_etag)
        parsed_request_id = UUID(str(request_id))
        scope = IdempotencyScope(
            workspace_id=workspace_id,
            caller_type=context.actor_type,
            caller_id=context.actor_id,
            operation="billing.record.issue",
            method="POST",
            route=f"/v1/billing_records/{record_id}/issue",
        )
        fingerprint_payload = {"record_id": str(record_id), "expected_version": expected_version}

        def _action():
            # Lock order: Workspace -> BillingSequence -> BillingRecord
            locked = self.authority.authorize(actor, workspace_id, write=True, lock=True)
            visible_exists = (
                visible_billing_queryset(workspace_id, locked.scope).filter(pk=record_id).exists()
            )
            if not visible_exists:
                raise BillingRecordNotFound
            now = self.clock()
            record_type_and_status = (
                visible_billing_queryset(workspace_id, locked.scope)
                .filter(pk=record_id)
                .values_list("record_type", "status", "total_minor", "version")
                .first()
            )
            if record_type_and_status is None:
                raise BillingRecordNotFound
            record_type, status, total_minor, version = record_type_and_status
            if version != expected_version:
                raise StaleBillingVersion
            if status != "draft":
                raise InvalidBillingTransition("Only draft billing records can be issued.")

            line_count = BillingLineItem.objects.filter(billing_record_id=record_id).count()
            if not can_issue(status, total_minor, line_count):
                raise InvalidBillingTransition("Billing record must have positive total and items.")

            invoice_number = _next_invoice_number(workspace_id, record_type, now)
            record = (
                visible_billing_queryset(workspace_id, locked.scope)
                .select_for_update()
                .filter(pk=record_id)
                .first()
            )
            if record is None:
                raise BillingRecordNotFound
            effective_at = _monotonic(now, record.updated_at)
            record.invoice_number = invoice_number
            record.status = "issued"
            record.issued_at = effective_at
            record.version += 1
            record.updated_at = effective_at
            record.save(
                update_fields=["invoice_number", "status", "issued_at", "version", "updated_at"]
            )
            record_billing_audit(
                workspace_id,
                locked.actor_id,
                action=BILLING_RECORD_ISSUED,
                occurred_at=effective_at,
                metadata=_audit_metadata(record, locked.actor_type),
                request_id=parsed_request_id,
            )
            record_billing_record_event(
                workspace_id=workspace_id,
                event_type="billing_record.issued",
                billing_record_id=record.pk,
                record_type=record.record_type,
                invoice_number=record.invoice_number,
                status=record.status,
                currency=record.currency,
                total_minor=record.total_minor,
                paid_minor=record.paid_minor,
                updated_at=effective_at,
                request_id=parsed_request_id,
                actor_type=locked.actor_type,
                actor_id=locked.actor_id,
            )
            loaded = BillingRecord.objects.prefetch_related("line_items").filter(pk=record.pk).get()
            snap = snapshot_for_record(loaded)
            return 200, snap.body

        try:
            outcome = self.idempotency.run_atomic(
                scope, idempotency_key, fingerprint_payload, _action
            )
        except (
            DependencyUnavailable,
            WorkspaceUnavailable,
            OperationalError,
            InterfaceError,
        ) as err:
            self._handle_db_error(err)
        return BillingSnapshot(
            body=outcome.body, etag=format_etag(outcome.body["version"])
        ), outcome.replayed

    def void_record(
        self,
        actor,
        workspace_id: UUID,
        record_id: UUID,
        *,
        expected_etag: str | None,
        request_id: str | UUID,
    ) -> BillingSnapshot:
        try:
            context = self.authority.authorize(actor, workspace_id, write=True, lock=False)
        except (DependencyUnavailable, WorkspaceUnavailable) as error:
            raise BillingUnavailable from error
        self._admit("write", context, workspace_id, actor.source)

        expected_version = _require_expected_version(expected_etag)
        parsed_request_id = UUID(str(request_id))

        try:
            with transaction.atomic():
                locked = self.authority.authorize(actor, workspace_id, write=True, lock=True)
                record = (
                    visible_billing_queryset(workspace_id, locked.scope)
                    .select_for_update()
                    .filter(pk=record_id)
                    .first()
                )
                if record is None:
                    raise BillingRecordNotFound
                if record.version != expected_version:
                    raise StaleBillingVersion
                if not can_void(record.status, record.paid_minor):
                    raise InvalidBillingTransition(
                        "Only draft or unpaid issued billing records can be voided."
                    )

                now = _monotonic(self.clock(), record.updated_at)
                record.status = "void"
                record.voided_at = now
                record.version += 1
                record.updated_at = now
                record.save(update_fields=["status", "voided_at", "version", "updated_at"])

                record_billing_audit(
                    workspace_id,
                    locked.actor_id,
                    action=BILLING_RECORD_VOIDED,
                    occurred_at=now,
                    metadata=_audit_metadata(record, locked.actor_type),
                    request_id=parsed_request_id,
                )
                record_billing_record_event(
                    workspace_id=workspace_id,
                    event_type="billing_record.voided",
                    billing_record_id=record.pk,
                    record_type=record.record_type,
                    invoice_number=record.invoice_number,
                    status=record.status,
                    currency=record.currency,
                    total_minor=record.total_minor,
                    paid_minor=record.paid_minor,
                    updated_at=now,
                    request_id=parsed_request_id,
                    actor_type=locked.actor_type,
                    actor_id=locked.actor_id,
                )
                loaded = (
                    BillingRecord.objects.prefetch_related("line_items").filter(pk=record.pk).get()
                )
                return snapshot_for_record(loaded)
        except (
            DependencyUnavailable,
            WorkspaceUnavailable,
            OperationalError,
            InterfaceError,
        ) as err:
            self._handle_db_error(err)
