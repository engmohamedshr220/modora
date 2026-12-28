"""Provider-neutral refund service with cumulative cap guard and lock-free gateway calls."""

from datetime import timedelta
from uuid import UUID

from django.conf import settings
from django.db import connection, transaction
from django.db.models import F, Q, Sum
from django.utils import timezone

from apps.billing.application.settlement import (
    apply_refund_settlement,
    lock_billing_record_for_settlement,
)
from apps.integrations.application.events import record_payment_refunded_event
from apps.integrations.application.idempotency import (
    IdempotencyKeyInvalid,
    IdempotencyScope,
    IdempotencyService,
)
from apps.payments.application.ports import CursorPage, PaymentAuthority, RefundDTO
from apps.payments.application.selectors import get_refund, list_refunds, refund_to_dto
from apps.payments.domain.errors import (
    GatewayContractUnverifiedError,
    GatewayDisabledError,
    GatewayRejectedError,
    GatewayTimeoutError,
    InvalidPaymentTransitionError,
    PaymentAttemptNotFoundError,
    PaymentUnavailableError,
    PaymentValidationError,
    RefundNotFoundError,
)
from apps.payments.domain.gateway import (
    CAPABILITY_REFUND,
    CAPABILITY_VERIFY_REFUND,
    RefundRequest,
    RefundResult,
    RefundVerificationGateway,
    VerifyRefundRequest,
)
from apps.payments.domain.transitions import (
    TERMINAL_REFUND_STATUSES,
    assert_refund_transition,
    make_internal_reference,
    validate_reason_code,
    validate_refund_amount,
)
from apps.payments.gateways.registry import GatewayRegistry
from apps.payments.infrastructure.rate_limit import PaymentRateLimiter
from apps.payments.infrastructure.secret_store import FernetGatewaySecretStore
from apps.payments.models import PaymentAttempt, Refund
from apps.workspaces.application.audit import record_payment_audit
from apps.workspaces.application.permissions import lock_workspace, scope_allows_target
from apps.workspaces.domain.audit import PAYMENT_RECONCILED, PAYMENT_REFUNDED

_ALLOWED_REFUND_KEYS = frozenset({"amount_minor", "reason_code"})


class RefundService:
    def __init__(
        self,
        authority: PaymentAuthority,
        registry: GatewayRegistry,
        secret_store: FernetGatewaySecretStore,
        rate_limiter: PaymentRateLimiter,
        idempotency: IdempotencyService,
        *,
        clock=None,
    ):
        self.authority = authority
        self.registry = registry
        self.secret_store = secret_store
        self.rate_limiter = rate_limiter
        self.idempotency = idempotency
        self.clock = clock or timezone.now

    def list_refunds(
        self,
        actor,
        workspace_id: UUID,
        *,
        limit: int = 25,
        cursor: str | None = None,
        payment_attempt_id: UUID | None = None,
        billing_record_id: UUID | None = None,
        status: str | None = None,
    ) -> CursorPage:
        ctx = self.authority.authorize(actor, workspace_id, action="read")
        self.rate_limiter.admit(
            "read",
            actor_type=ctx.actor_type,
            actor_id=ctx.actor_id,
            workspace_id=workspace_id,
            source=ctx.source,
        )
        return list_refunds(
            workspace_id,
            ctx.scope,
            limit=limit,
            cursor=cursor,
            payment_attempt_id=payment_attempt_id,
            billing_record_id=billing_record_id,
            status=status,
        )

    def get_refund(self, actor, workspace_id: UUID, refund_id: UUID) -> RefundDTO:
        ctx = self.authority.authorize(actor, workspace_id, action="read")
        self.rate_limiter.admit(
            "read",
            actor_type=ctx.actor_type,
            actor_id=ctx.actor_id,
            workspace_id=workspace_id,
            source=ctx.source,
        )
        return get_refund(workspace_id, refund_id, ctx.scope)

    def create_refund(
        self,
        actor,
        workspace_id: UUID,
        attempt_id: UUID,
        data: dict,
        *,
        idempotency_key: str | None,
        request_id: UUID | str | None,
    ) -> tuple[RefundDTO, bool]:
        ctx = self.authority.authorize(actor, workspace_id, action="refund")
        self.rate_limiter.admit(
            "refund",
            actor_type=ctx.actor_type,
            actor_id=ctx.actor_id,
            workspace_id=workspace_id,
            source=ctx.source,
        )
        if not idempotency_key or not isinstance(idempotency_key, str):
            raise IdempotencyKeyInvalid
        if set(data) - _ALLOWED_REFUND_KEYS:
            raise PaymentValidationError([("body", "invalid")])
        requested_amount = data.get("amount_minor")
        reason_code = validate_reason_code(data.get("reason_code"))

        canonical_payload = {
            "payment_attempt_id": str(attempt_id),
            "amount_minor": requested_amount,
            "reason_code": reason_code,
        }
        idem_scope = IdempotencyScope(
            workspace_id=workspace_id,
            caller_type=ctx.actor_type,
            caller_id=ctx.actor_id,
            operation="payments.refund.create",
            method="POST",
            route=f"/v1/payments/attempts/{attempt_id}/refunds",
        )
        idem_id, replay = self.idempotency.reserve(idem_scope, idempotency_key, canonical_payload)
        if replay is not None:
            dto = _refund_dto_from_dict(replay.body)
            get_refund(workspace_id, dto.id, ctx.scope)
            return dto, True

        now = self.clock()
        parsed_request_id = _coerce_uuid(request_id)
        refund_id = None
        billing_record_id = None
        adapter = None
        credentials = None
        refund_req = None

        # Pre-fetch billing_record_id without locks to enforce strict global lock order.
        candidate = (
            PaymentAttempt.objects.filter(pk=attempt_id, workspace_id=workspace_id)
            .values("id", "billing_record_id", "branch_id", "department_id")
            .first()
        )
        if candidate is None or not scope_allows_target(
            ctx.scope,
            branch_id=candidate["branch_id"],
            department_id=candidate["department_id"],
        ):
            self.idempotency.release(idem_id)
            raise PaymentAttemptNotFoundError
        billing_record_id = candidate["billing_record_id"]

        # Phase 1: Short DB TX — reserve pending Refund under Workspace -> BillingRecord -> PaymentAttempt.
        try:
            with transaction.atomic():
                ctx = self.authority.authorize(actor, workspace_id, action="refund", lock=True)
                lock_billing_record_for_settlement(
                    workspace_id=workspace_id,
                    billing_record_id=billing_record_id,
                )
                attempt = (
                    PaymentAttempt.objects.select_for_update(of=("self",))
                    .select_related("merchant_config")
                    .filter(pk=attempt_id, workspace_id=workspace_id)
                    .first()
                )
                if attempt is None or not scope_allows_target(
                    ctx.scope, branch_id=attempt.branch_id, department_id=attempt.department_id
                ):
                    raise PaymentAttemptNotFoundError
                if attempt.status != "succeeded":
                    raise InvalidPaymentTransitionError(
                        "Only succeeded payment attempts can be refunded."
                    )

                adapter = self.registry.get(attempt.provider)
                if not adapter.supports(CAPABILITY_REFUND):
                    raise GatewayContractUnverifiedError(attempt.provider)
                if not adapter.is_enabled():
                    raise GatewayDisabledError(attempt.provider)

                reserved_total = (
                    Refund.objects.filter(
                        payment_attempt_id=attempt.id,
                        status__in=("pending", "succeeded", "unknown"),
                    ).aggregate(total=Sum("amount_minor"))["total"]
                    or 0
                )
                amount_minor = validate_refund_amount(
                    requested_amount, attempt.amount_minor, reserved_total
                )
                credentials = self.secret_store.decrypt_credentials(
                    attempt.merchant_config.encrypted_credentials
                )

                refund = Refund.objects.create(
                    workspace_id=workspace_id,
                    payment_attempt=attempt,
                    billing_record_id=attempt.billing_record_id,
                    merchant_config=attempt.merchant_config,
                    provider=attempt.provider,
                    merchant_ref=attempt.merchant_ref,
                    internal_reference=make_internal_reference("ref"),
                    amount_minor=amount_minor,
                    currency=attempt.currency,
                    reason_code=reason_code,
                    status="pending",
                    branch_id=attempt.branch_id,
                    department_id=attempt.department_id,
                    created_at=now,
                    updated_at=now,
                )
                refund_id = refund.id
                refund_req = RefundRequest(
                    workspace_id=str(workspace_id),
                    merchant_ref=attempt.merchant_ref,
                    internal_reference=refund.internal_reference,
                    payment_internal_reference=attempt.internal_reference,
                    provider_tx_ref=attempt.provider_tx_ref,
                    amount_minor=amount_minor,
                    currency=attempt.currency,
                    reason_code=reason_code,
                )
        except Exception:
            self.idempotency.release(idem_id)
            raise

        # Phase 2: External gateway refund call STRICTLY outside DB transaction / locks.
        if connection.in_atomic_block:
            raise RuntimeError("Refund gateway call must not hold DB transaction.")
        provider_refund_ref = None
        next_status = "pending"
        failure_code = None
        abort_error = None
        gateway_rejected = False
        try:
            result = adapter.refund_payment(refund_req, credentials)
            next_status = result.status
            provider_refund_ref = result.provider_refund_ref
            failure_code = result.failure_code
        except GatewayTimeoutError:
            next_status = "unknown"
            failure_code = "gateway_timeout"
        except GatewayRejectedError as error:
            next_status = "failed"
            failure_code = error.failure_code
            gateway_rejected = True
        except (GatewayContractUnverifiedError, GatewayDisabledError) as error:
            next_status = "failed"
            failure_code = error.code
            abort_error = error
        except Exception:  # noqa: BLE001 — ambiguous provider error keeps quota reserved safely
            next_status = "unknown"
            failure_code = "gateway_error"

        # Phase 3: Short DB TX — finalize Refund, settle billing record if applicable, emit event/audit.
        # Lock workspace (without re-authorizing actor) so mid-call revocation cannot drop a settled refund.
        phase3_now = self.clock()
        # Keep the idempotency reservation if finalization fails after the external call.
        with transaction.atomic():
            if not lock_workspace(workspace_id):
                raise PaymentAttemptNotFoundError
            lock_billing_record_for_settlement(
                workspace_id=workspace_id,
                billing_record_id=billing_record_id,
            )
            attempt = PaymentAttempt.objects.select_for_update().get(
                pk=attempt_id, workspace_id=workspace_id
            )
            refund = Refund.objects.select_for_update().get(pk=refund_id, workspace_id=workspace_id)
            if refund.status in TERMINAL_REFUND_STATUSES:
                dto = refund_to_dto(refund)
                self.idempotency.complete(idem_id, 201, dto.to_dict())
                return dto, False
            self._apply_outcome(
                refund,
                attempt,
                RefundResult(next_status, provider_refund_ref, failure_code),
                performed_at=phase3_now,
                actor_type=ctx.actor_type,
                actor_id=ctx.actor_id,
                request_id=parsed_request_id,
                source="initiation",
            )
            dto = refund_to_dto(refund)
            if abort_error is None:
                if gateway_rejected:
                    self.idempotency.release(idem_id)
                else:
                    self.idempotency.complete(idem_id, 201, dto.to_dict())

        if abort_error is not None:
            self.idempotency.release(idem_id)
            raise abort_error
        return dto, False

    def reconcile_refund(
        self,
        actor,
        workspace_id: UUID,
        refund_id: UUID,
        *,
        request_id: UUID | str | None,
    ) -> RefundDTO:
        ctx = self.authority.authorize(actor, workspace_id, action="refund")
        self.rate_limiter.admit(
            "refund",
            actor_type=ctx.actor_type,
            actor_id=ctx.actor_id,
            workspace_id=workspace_id,
            source=ctx.source,
        )
        refund = self._reconcilable_refund(workspace_id, refund_id)
        if not scope_allows_target(
            ctx.scope, branch_id=refund.branch_id, department_id=refund.department_id
        ):
            raise RefundNotFoundError
        return self._verify_refund(
            refund,
            actor=actor,
            actor_type=ctx.actor_type,
            actor_id=ctx.actor_id,
            request_id=_coerce_uuid(request_id),
        )

    def reconcile_refunds_batch(self, *, batch_size: int = 50) -> int:
        eligible_providers = [
            provider.provider
            for provider in self.registry.list_providers()
            if provider.enabled and CAPABILITY_VERIFY_REFUND in provider.supported_capabilities
        ]
        now = self.clock()
        cutoff = now - timedelta(seconds=60)
        pending_cutoff = now - timedelta(seconds=settings.PAYMENTS_TIMEOUT_UNKNOWN_SECONDS)
        eligible = (
            Refund.objects.filter(provider__in=eligible_providers)
            .filter(Q(status="unknown") | Q(status="pending", created_at__lte=pending_cutoff))
            .filter(
                Q(verification_checked_at__isnull=True) | Q(verification_checked_at__lte=cutoff)
            )
        )
        with transaction.atomic():
            candidates = list(
                eligible.select_for_update(skip_locked=True)
                .order_by(F("verification_checked_at").asc(nulls_first=True), "created_at", "id")
                .values_list("workspace_id", "id")[:batch_size]
            )
            Refund.objects.filter(id__in=[refund_id for _, refund_id in candidates]).update(
                verification_checked_at=now
            )
        reconciled = 0
        for workspace_id, refund_id in candidates:
            refund = self._reconcilable_refund(workspace_id, refund_id)
            try:
                result = self._verify_refund(
                    refund,
                    actor=None,
                    actor_type="system",
                    actor_id=refund.id,
                    request_id=None,
                )
            except (
                GatewayTimeoutError,
                GatewayDisabledError,
                GatewayContractUnverifiedError,
                InvalidPaymentTransitionError,
                PaymentUnavailableError,
            ):
                continue
            reconciled += int(result.status in TERMINAL_REFUND_STATUSES)
        return reconciled

    @staticmethod
    def _reconcilable_refund(workspace_id: UUID, refund_id: UUID) -> Refund:
        refund = (
            Refund.objects.select_related("merchant_config")
            .filter(pk=refund_id, workspace_id=workspace_id)
            .first()
        )
        if refund is None:
            raise RefundNotFoundError
        return refund

    def _verify_refund(
        self,
        refund: Refund,
        *,
        actor,
        actor_type: str,
        actor_id: UUID,
        request_id: UUID | None,
    ) -> RefundDTO:
        if refund.status in TERMINAL_REFUND_STATUSES:
            return refund_to_dto(refund)
        adapter = self.registry.get(refund.provider)
        if not adapter.supports(CAPABILITY_VERIFY_REFUND) or not isinstance(
            adapter, RefundVerificationGateway
        ):
            raise GatewayContractUnverifiedError(refund.provider)
        if not adapter.is_enabled():
            raise GatewayDisabledError(refund.provider)
        credentials = self.secret_store.decrypt_credentials(
            refund.merchant_config.encrypted_credentials
        )
        if connection.in_atomic_block:
            raise RuntimeError("Refund verification must not hold a database transaction.")
        verified = adapter.verify_refund(
            VerifyRefundRequest(
                workspace_id=str(refund.workspace_id),
                merchant_ref=refund.merchant_ref,
                internal_reference=refund.internal_reference,
                provider_refund_ref=refund.provider_refund_ref,
                amount_minor=refund.amount_minor,
                currency=refund.currency,
            ),
            credentials,
        )
        result = verified.outcome
        if (
            verified.merchant_ref != refund.merchant_ref
            or verified.internal_reference != refund.internal_reference
            or verified.amount_minor != refund.amount_minor
            or verified.currency != refund.currency
        ):
            raise InvalidPaymentTransitionError("Verified refund details mismatch.")
        performed_at = self.clock()
        with transaction.atomic():
            if actor is not None:
                ctx = self.authority.authorize(
                    actor, refund.workspace_id, action="refund", lock=True
                )
            elif not lock_workspace(refund.workspace_id):
                raise RefundNotFoundError
            lock_billing_record_for_settlement(
                workspace_id=refund.workspace_id,
                billing_record_id=refund.billing_record_id,
            )
            attempt = PaymentAttempt.objects.select_for_update().get(
                pk=refund.payment_attempt_id, workspace_id=refund.workspace_id
            )
            locked = Refund.objects.select_for_update().get(
                pk=refund.id, workspace_id=refund.workspace_id
            )
            if actor is not None and not scope_allows_target(
                ctx.scope, branch_id=locked.branch_id, department_id=locked.department_id
            ):
                raise RefundNotFoundError
            if (
                locked.status in TERMINAL_REFUND_STATUSES
                or result.status not in TERMINAL_REFUND_STATUSES
            ):
                return refund_to_dto(locked)
            if (
                locked.provider_refund_ref
                and result.provider_refund_ref
                and locked.provider_refund_ref != result.provider_refund_ref
            ):
                raise InvalidPaymentTransitionError("Verified refund reference mismatch.")
            if result.status == "succeeded" and not (
                locked.provider_refund_ref or result.provider_refund_ref
            ):
                raise InvalidPaymentTransitionError(
                    "Verified refund is missing a provider reference."
                )
            self._apply_outcome(
                locked,
                attempt,
                result,
                performed_at=performed_at,
                actor_type=actor_type,
                actor_id=actor_id,
                request_id=request_id,
                source="verification",
            )
            return refund_to_dto(locked)

    @staticmethod
    def _apply_outcome(
        refund: Refund,
        attempt: PaymentAttempt,
        result: RefundResult,
        *,
        performed_at,
        actor_type: str,
        actor_id: UUID,
        request_id: UUID | None,
        source: str,
    ) -> None:
        if result.status != refund.status:
            assert_refund_transition(refund.status, result.status)
        effective_at = max(performed_at, refund.updated_at)
        refund.status = result.status
        refund.provider_refund_ref = result.provider_refund_ref or refund.provider_refund_ref
        refund.failure_code = result.failure_code
        refund.updated_at = effective_at
        if result.status == "succeeded":
            refund.settled_at = effective_at
            # Only adjust BillingRecord.refunded_minor if the payment had settled into it.
            if attempt.reconciliation_status == "none":
                apply_refund_settlement(
                    workspace_id=refund.workspace_id,
                    billing_record_id=attempt.billing_record_id,
                    refunded_minor=refund.amount_minor,
                    currency=refund.currency,
                    occurred_at=effective_at,
                    request_id=request_id,
                    actor_type=actor_type,
                    actor_id=actor_id,
                )
        elif result.status == "failed":
            refund.failed_at = effective_at
        refund.save(
            update_fields=[
                "status",
                "provider_refund_ref",
                "failure_code",
                "settled_at",
                "failed_at",
                "updated_at",
            ]
        )

        if result.status == "succeeded":
            record_payment_refunded_event(
                workspace_id=refund.workspace_id,
                refund_id=refund.id,
                payment_attempt_id=attempt.id,
                billing_record_id=attempt.billing_record_id,
                provider=refund.provider,
                internal_reference=refund.internal_reference,
                provider_refund_ref=refund.provider_refund_ref,
                amount_minor=refund.amount_minor,
                currency=refund.currency,
                reason_code=refund.reason_code,
                status=refund.status,
                updated_at=refund.updated_at,
                request_id=request_id,
                actor_type=actor_type,
                actor_id=actor_id,
            )
        record_payment_audit(
            refund.workspace_id,
            actor_id,
            action=PAYMENT_RECONCILED
            if source == "verification" and result.status == "failed"
            else PAYMENT_REFUNDED,
            occurred_at=refund.updated_at,
            request_id=request_id,
            metadata={
                "refund_id": str(refund.id),
                "payment_attempt_id": str(attempt.id),
                "billing_record_id": str(attempt.billing_record_id),
                "provider": refund.provider,
                "internal_reference": refund.internal_reference,
                "amount_minor": refund.amount_minor,
                "currency": refund.currency,
                "reason_code": refund.reason_code,
                "status": refund.status,
                "failure_code": refund.failure_code,
                "actor_type": actor_type,
                "source": source,
            },
        )


def _coerce_uuid(raw) -> UUID | None:
    if raw is None or isinstance(raw, UUID):
        return raw
    try:
        return UUID(str(raw))
    except (ValueError, TypeError):
        return None


def _refund_dto_from_dict(body: dict) -> RefundDTO:
    return RefundDTO(
        id=UUID(body["id"]),
        payment_attempt_id=UUID(body["payment_attempt_id"]),
        billing_record_id=UUID(body["billing_record_id"]),
        provider=body["provider"],
        merchant_ref=body["merchant_ref"],
        internal_reference=body["internal_reference"],
        provider_refund_ref=body["provider_refund_ref"],
        amount_minor=body["amount_minor"],
        currency=body["currency"],
        reason_code=body["reason_code"],
        status=body["status"],
        failure_code=body["failure_code"],
        created_at=body["created_at"],
        settled_at=body["settled_at"],
        failed_at=body["failed_at"],
        updated_at=body["updated_at"],
    )
