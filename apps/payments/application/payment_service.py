"""Provider-neutral checkout initiation, reconciliation, and late-payment resolution."""

from datetime import timedelta
from uuid import UUID

from django.conf import settings
from django.db import connection, transaction
from django.db.models import Count, F, Q, Sum
from django.utils import timezone

from apps.billing.application.settlement import (
    apply_payment_settlement,
    lock_billing_record_for_settlement,
)
from apps.billing.domain.errors import BillingRecordNotFound
from apps.integrations.application.events import record_payment_event
from apps.integrations.application.idempotency import (
    IdempotencyKeyInvalid,
    IdempotencyScope,
    IdempotencyService,
)
from apps.payments.application.ports import (
    CursorPage,
    PaymentAttemptDTO,
    PaymentAuthority,
    PaymentReference,
)
from apps.payments.application.selectors import attempt_to_dto, get_attempt, list_attempts
from apps.payments.domain.errors import (
    BillingRecordNotFoundError,
    GatewayContractUnverifiedError,
    GatewayDisabledError,
    GatewayRejectedError,
    GatewayTimeoutError,
    InvalidPaymentTransitionError,
    PaymentAttemptNotFoundError,
    PaymentConfigNotFoundError,
    PaymentPreconditionRequiredError,
    PaymentValidationError,
    ReconciliationRequiredError,
    StalePaymentVersionError,
)
from apps.payments.domain.gateway import (
    CAPABILITY_CHECKOUT,
    CAPABILITY_VERIFY,
    CheckoutRequest,
    VerifyRequest,
)
from apps.payments.domain.transitions import (
    TERMINAL_ATTEMPT_STATUSES,
    assert_attempt_transition,
    can_resolve_reconciliation,
    make_internal_reference,
    validate_checkout_amount,
    validate_resolution_code,
    validate_return_url,
)
from apps.payments.gateways.registry import GatewayRegistry
from apps.payments.infrastructure.rate_limit import PaymentRateLimiter
from apps.payments.infrastructure.secret_store import FernetGatewaySecretStore
from apps.payments.models import MerchantGatewayConfig, PaymentAttempt
from apps.workspaces.application.audit import record_payment_audit
from apps.workspaces.application.permissions import lock_workspace, scope_allows_target
from apps.workspaces.domain.audit import (
    PAYMENT_FAILED,
    PAYMENT_INITIATED,
    PAYMENT_LATE_FLAGGED,
    PAYMENT_RECONCILED,
    PAYMENT_SUCCEEDED,
)

_ALLOWED_CHECKOUT_KEYS = frozenset(
    {"billing_record_id", "gateway_config_id", "amount_minor", "return_url"}
)
_ALLOWED_RESOLVE_KEYS = frozenset({"resolution_code"})


class PaymentService:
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

    def create_reference(
        self,
        *,
        actor,
        workspace_id: UUID,
        billing_record_id: UUID,
        gateway_config_id: UUID | None = None,
        amount_minor: int | None = None,
        return_url: str | None = None,
    ) -> PaymentReference:
        return PaymentReference(
            self,
            actor=actor,
            workspace_id=workspace_id,
            billing_record_id=billing_record_id,
            gateway_config_id=gateway_config_id,
            amount_minor=amount_minor,
            return_url=return_url,
        )

    def list_attempts(
        self,
        actor,
        workspace_id: UUID,
        *,
        limit: int = 25,
        cursor: str | None = None,
        billing_record_id: UUID | None = None,
        status: str | None = None,
        reconciliation_status: str | None = None,
    ) -> CursorPage:
        ctx = self.authority.authorize(actor, workspace_id, action="read")
        self.rate_limiter.admit(
            "read",
            actor_type=ctx.actor_type,
            actor_id=ctx.actor_id,
            workspace_id=workspace_id,
            source=ctx.source,
        )
        return list_attempts(
            workspace_id,
            ctx.scope,
            limit=limit,
            cursor=cursor,
            billing_record_id=billing_record_id,
            status=status,
            reconciliation_status=reconciliation_status,
        )

    def get_attempt(self, actor, workspace_id: UUID, attempt_id: UUID) -> PaymentAttemptDTO:
        ctx = self.authority.authorize(actor, workspace_id, action="read")
        self.rate_limiter.admit(
            "read",
            actor_type=ctx.actor_type,
            actor_id=ctx.actor_id,
            workspace_id=workspace_id,
            source=ctx.source,
        )
        return get_attempt(workspace_id, attempt_id, ctx.scope)

    def initiate_checkout(
        self,
        actor,
        workspace_id: UUID,
        data: dict,
        *,
        idempotency_key: str | None,
        request_id: UUID | str | None,
    ) -> tuple[PaymentAttemptDTO, bool]:
        ctx = self.authority.authorize(actor, workspace_id, action="write")
        self.rate_limiter.admit(
            "checkout",
            actor_type=ctx.actor_type,
            actor_id=ctx.actor_id,
            workspace_id=workspace_id,
            source=ctx.source,
        )
        if not idempotency_key or not isinstance(idempotency_key, str):
            raise IdempotencyKeyInvalid
        if set(data) - _ALLOWED_CHECKOUT_KEYS:
            raise PaymentValidationError([("body", "invalid")])

        billing_record_id = _parse_uuid_field(data.get("billing_record_id"), "billing_record_id")
        raw_config_id = data.get("gateway_config_id")
        gateway_config_id = (
            _parse_uuid_field(raw_config_id, "gateway_config_id")
            if raw_config_id is not None
            else None
        )
        requested_amount = data.get("amount_minor")
        return_url = validate_return_url(data.get("return_url"))

        canonical_payload = {
            "billing_record_id": str(billing_record_id),
            "gateway_config_id": str(gateway_config_id) if gateway_config_id else None,
            "amount_minor": requested_amount,
            "return_url": return_url,
        }
        idem_scope = IdempotencyScope(
            workspace_id=workspace_id,
            caller_type=ctx.actor_type,
            caller_id=ctx.actor_id,
            operation="payments.checkout.initiate",
            method="POST",
            route="/v1/payments/checkout",
        )
        idem_id, replay = self.idempotency.reserve(idem_scope, idempotency_key, canonical_payload)
        if replay is not None:
            dto = _dto_from_dict(replay.body)
            get_attempt(workspace_id, dto.id, ctx.scope)
            return dto, True

        parsed_request_id = _coerce_uuid(request_id)
        now = self.clock()
        attempt_id = None
        adapter = None
        credentials = None
        checkout_req = None

        # Phase 1: Short DB TX — reserve pending PaymentAttempt under strict lock order.
        try:
            with transaction.atomic():
                ctx = self.authority.authorize(actor, workspace_id, action="write", lock=True)
                try:
                    snapshot = lock_billing_record_for_settlement(
                        workspace_id=workspace_id, billing_record_id=billing_record_id
                    )
                except BillingRecordNotFound as error:
                    raise BillingRecordNotFoundError from error
                if not scope_allows_target(
                    ctx.scope,
                    branch_id=snapshot.branch_id,
                    department_id=snapshot.department_id,
                ):
                    raise BillingRecordNotFoundError
                if snapshot.status not in ("issued", "partially_paid"):
                    raise InvalidPaymentTransitionError(
                        f"Billing record status '{snapshot.status}' is not payable."
                    )

                exposure = PaymentAttempt.objects.filter(
                    workspace_id=workspace_id,
                    billing_record_id=billing_record_id,
                    status__in=("pending", "unknown"),
                ).aggregate(
                    reserved=Sum("amount_minor", default=0),
                    uncertain=Count("id", filter=Q(status="unknown")),
                )
                if exposure["uncertain"]:
                    raise ReconciliationRequiredError
                amount_minor = validate_checkout_amount(
                    requested_amount, snapshot.balance_due_minor
                )
                available = snapshot.balance_due_minor - exposure["reserved"]
                if available <= 0 or (requested_amount is not None and amount_minor > available):
                    raise ReconciliationRequiredError
                amount_minor = min(amount_minor, available)

                config = _select_active_config(workspace_id, gateway_config_id)
                adapter = self.registry.get(config.provider)
                if not adapter.supports(CAPABILITY_CHECKOUT):
                    raise GatewayContractUnverifiedError(config.provider)
                if not adapter.is_enabled():
                    raise GatewayDisabledError(config.provider)

                credentials = self.secret_store.decrypt_credentials(config.encrypted_credentials)

                attempt = PaymentAttempt.objects.create(
                    workspace_id=workspace_id,
                    billing_record_id=billing_record_id,
                    merchant_config=config,
                    provider=config.provider,
                    merchant_ref=config.merchant_ref,
                    internal_reference=make_internal_reference("pay"),
                    amount_minor=amount_minor,
                    currency=snapshot.currency,
                    status="pending",
                    reconciliation_status="none",
                    branch_id=snapshot.branch_id,
                    department_id=snapshot.department_id,
                    version=1,
                    initiated_at=now,
                    created_at=now,
                    updated_at=now,
                )
                attempt_id = attempt.id
                checkout_req = CheckoutRequest(
                    workspace_id=str(workspace_id),
                    merchant_ref=config.merchant_ref,
                    internal_reference=attempt.internal_reference,
                    amount_minor=amount_minor,
                    currency=snapshot.currency,
                    billing_record_id=str(billing_record_id),
                    return_url=return_url,
                )
        except Exception:
            self.idempotency.release(idem_id)
            raise

        # Phase 2: External gateway call STRICTLY outside DB transaction / locks.
        if connection.in_atomic_block:
            raise RuntimeError("Gateway call must not hold DB transaction.")
        provider_tx_ref = None
        checkout_url = None
        next_status = "pending"
        failure_code = None
        abort_error = None
        try:
            result = adapter.initiate_checkout(checkout_req, credentials)
            provider_tx_ref = result.provider_tx_ref
            checkout_url = result.checkout_url
            # Successful capture requires the authoritative settlement flow.
            next_status = result.status if result.status in ("pending", "failed") else "unknown"
            failure_code = result.failure_code
        except GatewayTimeoutError:
            next_status = "unknown"
            failure_code = "gateway_timeout"
        except GatewayRejectedError as error:
            next_status = "failed"
            failure_code = error.failure_code
        except (GatewayContractUnverifiedError, GatewayDisabledError) as error:
            next_status = "failed"
            failure_code = error.code
            abort_error = error
        except Exception:  # noqa: BLE001 — uncertain provider outcome retains the reservation
            next_status = "unknown"
            failure_code = "gateway_error"

        # Phase 3: Short DB TX — persist provider outcome, emit event/audit, finalize idempotency.
        phase3_now = self.clock()
        # Keep the idempotency reservation if finalization fails after the external call.
        with transaction.atomic():
            attempt = PaymentAttempt.objects.select_for_update().get(
                pk=attempt_id, workspace_id=workspace_id
            )
            # Preserve state if an intervening webhook settled/failed/flagged the attempt during Phase 2.
            if attempt.status != "pending":
                update_fields: list[str] = []
                if provider_tx_ref and not attempt.provider_tx_ref:
                    attempt.provider_tx_ref = provider_tx_ref
                    update_fields.append("provider_tx_ref")
                if checkout_url and not attempt.checkout_url:
                    attempt.checkout_url = checkout_url
                    update_fields.append("checkout_url")
                if update_fields:
                    attempt.updated_at = max(phase3_now, attempt.updated_at)
                    update_fields.append("updated_at")
                    attempt.save(update_fields=update_fields)
                dto = attempt_to_dto(attempt)
                self.idempotency.complete(idem_id, 201, dto.to_dict())
                return dto, False

            if next_status != "pending":
                assert_attempt_transition(attempt.status, next_status)
            attempt.provider_tx_ref = provider_tx_ref
            attempt.checkout_url = checkout_url
            attempt.status = next_status
            attempt.failure_code = failure_code
            if next_status == "failed":
                attempt.failed_at = phase3_now
            attempt.updated_at = max(phase3_now, attempt.updated_at)
            attempt.save(
                update_fields=[
                    "provider_tx_ref",
                    "checkout_url",
                    "status",
                    "failure_code",
                    "failed_at",
                    "updated_at",
                ]
            )

            event_type = PAYMENT_FAILED if next_status == "failed" else PAYMENT_INITIATED
            if abort_error is None:
                record_payment_event(
                    workspace_id=workspace_id,
                    event_type=event_type,
                    payment_attempt_id=attempt.id,
                    billing_record_id=attempt.billing_record_id,
                    provider=attempt.provider,
                    internal_reference=attempt.internal_reference,
                    amount_minor=attempt.amount_minor,
                    currency=attempt.currency,
                    status=attempt.status,
                    provider_tx_ref=attempt.provider_tx_ref,
                    reconciliation_status=attempt.reconciliation_status,
                    updated_at=attempt.updated_at,
                    request_id=parsed_request_id,
                    actor_type=ctx.actor_type,
                    actor_id=ctx.actor_id,
                )
            record_payment_audit(
                workspace_id,
                ctx.actor_id,
                action=event_type,
                occurred_at=attempt.updated_at,
                request_id=parsed_request_id,
                metadata={
                    "payment_attempt_id": str(attempt.id),
                    "billing_record_id": str(attempt.billing_record_id),
                    "provider": attempt.provider,
                    "internal_reference": attempt.internal_reference,
                    "amount_minor": attempt.amount_minor,
                    "currency": attempt.currency,
                    "status": attempt.status,
                    "failure_code": attempt.failure_code,
                    "actor_type": ctx.actor_type,
                },
            )
            dto = attempt_to_dto(attempt)
            if abort_error is None:
                self.idempotency.complete(idem_id, 201, dto.to_dict())

        if abort_error is not None:
            self.idempotency.release(idem_id)
            raise abort_error
        return dto, False

    def reconcile_attempt(
        self,
        actor,
        workspace_id: UUID,
        attempt_id: UUID,
        *,
        request_id: UUID | str | None,
    ) -> PaymentAttemptDTO:
        ctx = self.authority.authorize(actor, workspace_id, action="write")
        self.rate_limiter.admit(
            "reconcile",
            actor_type=ctx.actor_type,
            actor_id=ctx.actor_id,
            workspace_id=workspace_id,
            source=ctx.source,
        )
        attempt = (
            PaymentAttempt.objects.select_related("merchant_config")
            .filter(pk=attempt_id, workspace_id=workspace_id)
            .first()
        )
        if attempt is None or not scope_allows_target(
            ctx.scope, branch_id=attempt.branch_id, department_id=attempt.department_id
        ):
            raise PaymentAttemptNotFoundError
        if attempt.status in TERMINAL_ATTEMPT_STATUSES:
            raise InvalidPaymentTransitionError("Payment attempt is already terminal.")

        return self._perform_reconciliation(
            attempt=attempt,
            actor_type=ctx.actor_type,
            actor_id=ctx.actor_id,
            request_id=_coerce_uuid(request_id),
        )

    def reconcile_attempt_system(self, attempt_id: UUID) -> PaymentAttemptDTO | None:
        attempt = (
            PaymentAttempt.objects.select_related("merchant_config").filter(pk=attempt_id).first()
        )
        if attempt is None or attempt.status in TERMINAL_ATTEMPT_STATUSES:
            return None
        adapter = self.registry.get(attempt.provider)
        if not adapter.supports(CAPABILITY_VERIFY) or not adapter.is_enabled():
            return None
        return self._perform_reconciliation(
            attempt=attempt,
            actor_type="system",
            actor_id=attempt.id,
            request_id=None,
        )

    def mark_stale_pending_unknown(self, *, now=None, batch_size: int = 50) -> int:
        current_time = now or self.clock()
        timeout_seconds = int(getattr(settings, "PAYMENTS_TIMEOUT_UNKNOWN_SECONDS", 900))
        cutoff = current_time - timedelta(seconds=timeout_seconds)
        with transaction.atomic():
            stale_ids = list(
                PaymentAttempt.objects.select_for_update(skip_locked=True)
                .filter(status="pending", initiated_at__lte=cutoff)
                .order_by("initiated_at", "id")
                .values_list("id", flat=True)[:batch_size]
            )
            if not stale_ids:
                return 0
            return PaymentAttempt.objects.filter(id__in=stale_ids, status="pending").update(
                status="unknown",
                failure_code="timeout_awaiting_reconciliation",
                updated_at=current_time,
                version=F("version") + 1,
            )

    def reconcile_unknown_batch(self, *, batch_size: int = 50) -> dict[str, int]:
        now = self.clock()
        marked = self.mark_stale_pending_unknown(now=now, batch_size=batch_size)
        verifiable_providers = [
            meta.provider
            for meta in self.registry.list_providers()
            if meta.enabled and CAPABILITY_VERIFY in meta.supported_capabilities
        ]
        if not verifiable_providers:
            return {"marked_unknown": marked, "reconciled": 0, "failed": 0}
        candidate_ids = list(
            PaymentAttempt.objects.filter(status="unknown", provider__in=verifiable_providers)
            .order_by("initiated_at", "id")
            .values_list("id", flat=True)[:batch_size]
        )
        reconciled = 0
        failed = 0
        for attempt_id in candidate_ids:
            try:
                result = self.reconcile_attempt_system(attempt_id)
                if result is not None and result.status in TERMINAL_ATTEMPT_STATUSES:
                    reconciled += 1
            except (GatewayTimeoutError, GatewayDisabledError, GatewayContractUnverifiedError):
                failed += 1
        return {"marked_unknown": marked, "reconciled": reconciled, "failed": failed}

    def resolve_reconciliation(
        self,
        actor,
        workspace_id: UUID,
        attempt_id: UUID,
        data: dict,
        *,
        expected_version: int | None,
        request_id: UUID | str | None,
    ) -> PaymentAttemptDTO:
        if expected_version is None:
            raise PaymentPreconditionRequiredError
        ctx = self.authority.authorize(actor, workspace_id, action="write")
        self.rate_limiter.admit(
            "reconcile",
            actor_type=ctx.actor_type,
            actor_id=ctx.actor_id,
            workspace_id=workspace_id,
            source=ctx.source,
        )
        if set(data) - _ALLOWED_RESOLVE_KEYS:
            raise PaymentValidationError([("body", "invalid")])
        resolution_code = validate_resolution_code(data.get("resolution_code"))
        now = self.clock()
        parsed_request_id = _coerce_uuid(request_id)

        with transaction.atomic():
            ctx = self.authority.authorize(actor, workspace_id, action="write", lock=True)
            attempt = (
                PaymentAttempt.objects.select_for_update()
                .filter(pk=attempt_id, workspace_id=workspace_id)
                .first()
            )
            if attempt is None or not scope_allows_target(
                ctx.scope, branch_id=attempt.branch_id, department_id=attempt.department_id
            ):
                raise PaymentAttemptNotFoundError
            if attempt.version != expected_version:
                raise StalePaymentVersionError
            if not can_resolve_reconciliation(attempt.reconciliation_status):
                raise InvalidPaymentTransitionError(
                    "Payment attempt does not require late-payment reconciliation."
                )
            attempt.reconciliation_status = "resolved"
            attempt.version += 1
            attempt.updated_at = max(now, attempt.updated_at)
            attempt.save(update_fields=["reconciliation_status", "version", "updated_at"])

            record_payment_audit(
                workspace_id,
                ctx.actor_id,
                action=PAYMENT_RECONCILED,
                occurred_at=attempt.updated_at,
                request_id=parsed_request_id,
                metadata={
                    "payment_attempt_id": str(attempt.id),
                    "billing_record_id": str(attempt.billing_record_id),
                    "provider": attempt.provider,
                    "internal_reference": attempt.internal_reference,
                    "reconciliation_status": attempt.reconciliation_status,
                    "resolution_code": resolution_code,
                    "version": attempt.version,
                    "actor_type": ctx.actor_type,
                },
            )
            return attempt_to_dto(attempt)

    def _perform_reconciliation(
        self,
        *,
        attempt: PaymentAttempt,
        actor_type: str,
        actor_id: UUID,
        request_id: UUID | None,
    ) -> PaymentAttemptDTO:
        adapter = self.registry.get(attempt.provider)
        if not adapter.supports(CAPABILITY_VERIFY):
            raise GatewayContractUnverifiedError(attempt.provider)
        if not adapter.is_enabled():
            raise GatewayDisabledError(attempt.provider)
        credentials = self.secret_store.decrypt_credentials(
            attempt.merchant_config.encrypted_credentials
        )
        verify_req = VerifyRequest(
            workspace_id=str(attempt.workspace_id),
            merchant_ref=attempt.merchant_ref,
            internal_reference=attempt.internal_reference,
            provider_tx_ref=attempt.provider_tx_ref,
            amount_minor=attempt.amount_minor,
            currency=attempt.currency,
        )
        if connection.in_atomic_block:
            raise RuntimeError("Gateway verify call must not hold DB transaction.")
        verified = adapter.verify_payment(verify_req, credentials)
        now = self.clock()

        with transaction.atomic():
            if not lock_workspace(attempt.workspace_id):
                raise PaymentAttemptNotFoundError
            lock_billing_record_for_settlement(
                workspace_id=attempt.workspace_id,
                billing_record_id=attempt.billing_record_id,
            )
            locked = PaymentAttempt.objects.select_for_update().get(
                pk=attempt.id, workspace_id=attempt.workspace_id
            )
            if locked.status in TERMINAL_ATTEMPT_STATUSES:
                return attempt_to_dto(locked)
            if verified.status == "pending" or verified.status == locked.status:
                return attempt_to_dto(locked)

            assert_attempt_transition(locked.status, verified.status)
            if verified.provider_tx_ref and not locked.provider_tx_ref:
                locked.provider_tx_ref = verified.provider_tx_ref

            effective_at = max(now, locked.updated_at)
            locked.updated_at = effective_at
            locked.version += 1

            if verified.status == "succeeded":
                if (
                    verified.amount_minor is not None
                    and verified.amount_minor != locked.amount_minor
                ) or (verified.currency is not None and verified.currency != locked.currency):
                    raise InvalidPaymentTransitionError("Verified amount or currency mismatch.")
                settlement = apply_payment_settlement(
                    workspace_id=locked.workspace_id,
                    billing_record_id=locked.billing_record_id,
                    settled_minor=locked.amount_minor,
                    currency=locked.currency,
                    occurred_at=effective_at,
                    request_id=request_id,
                    actor_type=actor_type,
                    actor_id=actor_id,
                )
                locked.status = "succeeded"
                locked.settled_at = effective_at
                if settlement.late_payment:
                    locked.reconciliation_status = "late_payment_review_required"
                    audit_action = PAYMENT_LATE_FLAGGED
                else:
                    audit_action = PAYMENT_SUCCEEDED
                locked.save(
                    update_fields=[
                        "status",
                        "provider_tx_ref",
                        "reconciliation_status",
                        "settled_at",
                        "version",
                        "updated_at",
                    ]
                )
                record_payment_event(
                    workspace_id=locked.workspace_id,
                    event_type=PAYMENT_SUCCEEDED,
                    payment_attempt_id=locked.id,
                    billing_record_id=locked.billing_record_id,
                    provider=locked.provider,
                    internal_reference=locked.internal_reference,
                    amount_minor=locked.amount_minor,
                    currency=locked.currency,
                    status=locked.status,
                    provider_tx_ref=locked.provider_tx_ref,
                    reconciliation_status=locked.reconciliation_status,
                    updated_at=locked.updated_at,
                    request_id=request_id,
                    actor_type=actor_type,
                    actor_id=actor_id,
                )
                record_payment_audit(
                    locked.workspace_id,
                    actor_id,
                    action=audit_action,
                    occurred_at=locked.updated_at,
                    request_id=request_id,
                    metadata={
                        "payment_attempt_id": str(locked.id),
                        "billing_record_id": str(locked.billing_record_id),
                        "provider": locked.provider,
                        "internal_reference": locked.internal_reference,
                        "amount_minor": locked.amount_minor,
                        "currency": locked.currency,
                        "status": locked.status,
                        "reconciliation_status": locked.reconciliation_status,
                        "reason": settlement.reason,
                        "source": "reconcile",
                        "actor_type": actor_type,
                    },
                )
            elif verified.status == "failed":
                locked.status = "failed"
                locked.failed_at = effective_at
                locked.failure_code = verified.failure_code or "provider_failed"
                locked.save(
                    update_fields=[
                        "status",
                        "provider_tx_ref",
                        "failure_code",
                        "failed_at",
                        "version",
                        "updated_at",
                    ]
                )
                record_payment_event(
                    workspace_id=locked.workspace_id,
                    event_type=PAYMENT_FAILED,
                    payment_attempt_id=locked.id,
                    billing_record_id=locked.billing_record_id,
                    provider=locked.provider,
                    internal_reference=locked.internal_reference,
                    amount_minor=locked.amount_minor,
                    currency=locked.currency,
                    status=locked.status,
                    provider_tx_ref=locked.provider_tx_ref,
                    reconciliation_status=locked.reconciliation_status,
                    updated_at=locked.updated_at,
                    request_id=request_id,
                    actor_type=actor_type,
                    actor_id=actor_id,
                )
                record_payment_audit(
                    locked.workspace_id,
                    actor_id,
                    action=PAYMENT_FAILED,
                    occurred_at=locked.updated_at,
                    request_id=request_id,
                    metadata={
                        "payment_attempt_id": str(locked.id),
                        "billing_record_id": str(locked.billing_record_id),
                        "provider": locked.provider,
                        "internal_reference": locked.internal_reference,
                        "failure_code": locked.failure_code,
                        "source": "reconcile",
                        "actor_type": actor_type,
                    },
                )
            else:
                locked.status = "unknown"
                locked.save(update_fields=["status", "provider_tx_ref", "version", "updated_at"])
                record_payment_audit(
                    locked.workspace_id,
                    actor_id,
                    action=PAYMENT_RECONCILED,
                    occurred_at=locked.updated_at,
                    request_id=request_id,
                    metadata={
                        "payment_attempt_id": str(locked.id),
                        "status": locked.status,
                        "source": "reconcile",
                        "actor_type": actor_type,
                    },
                )
            return attempt_to_dto(locked)


def _select_active_config(
    workspace_id: UUID, gateway_config_id: UUID | None
) -> MerchantGatewayConfig:
    if gateway_config_id is not None:
        config = MerchantGatewayConfig.objects.filter(
            pk=gateway_config_id, workspace_id=workspace_id, is_active=True
        ).first()
    else:
        config = (
            MerchantGatewayConfig.objects.filter(
                workspace_id=workspace_id, is_active=True, is_default=True
            )
            .order_by("-updated_at")
            .first()
        )
    if config is None:
        raise PaymentConfigNotFoundError("Active payment gateway configuration not found.")
    return config


def _parse_uuid_field(raw, field: str) -> UUID:
    if not isinstance(raw, str):
        raise PaymentValidationError([(field, "invalid")])
    try:
        parsed = UUID(raw)
        if str(parsed) != raw:
            raise ValueError
        return parsed
    except (ValueError, TypeError) as error:
        raise PaymentValidationError([(field, "invalid")]) from error


def _coerce_uuid(raw) -> UUID | None:
    if raw is None or isinstance(raw, UUID):
        return raw
    try:
        return UUID(str(raw))
    except (ValueError, TypeError):
        return None


def _dto_from_dict(body: dict) -> PaymentAttemptDTO:
    return PaymentAttemptDTO(
        id=UUID(body["id"]),
        billing_record_id=UUID(body["billing_record_id"]),
        gateway_config_id=UUID(body["gateway_config_id"]),
        provider=body["provider"],
        merchant_ref=body["merchant_ref"],
        internal_reference=body["internal_reference"],
        provider_tx_ref=body["provider_tx_ref"],
        amount_minor=body["amount_minor"],
        currency=body["currency"],
        status=body["status"],
        reconciliation_status=body["reconciliation_status"],
        checkout_url=body["checkout_url"],
        failure_code=body["failure_code"],
        version=body["version"],
        initiated_at=body["initiated_at"],
        settled_at=body["settled_at"],
        failed_at=body["failed_at"],
        created_at=body["created_at"],
        updated_at=body["updated_at"],
    )
