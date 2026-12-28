"""Verified inbound provider webhook processing with durable deduplication."""

from collections.abc import Mapping
from uuid import UUID

from django.db import IntegrityError, connection, transaction
from django.utils import timezone

from apps.billing.application.settlement import (
    apply_payment_settlement,
    lock_billing_record_for_settlement,
)
from apps.integrations.application.events import record_payment_event
from apps.payments.application.ports import WebhookResultDTO
from apps.payments.domain.errors import (
    GatewayContractUnverifiedError,
    GatewayDisabledError,
    PaymentAttemptNotFoundError,
    PaymentConfigNotFoundError,
    WebhookPayloadMismatchError,
)
from apps.payments.domain.gateway import CAPABILITY_WEBHOOK
from apps.payments.domain.transitions import verify_webhook_against_attempt
from apps.payments.gateways.registry import GatewayRegistry
from apps.payments.infrastructure.rate_limit import PaymentRateLimiter
from apps.payments.infrastructure.secret_store import FernetGatewaySecretStore
from apps.payments.models import MerchantGatewayConfig, PaymentAttempt, PaymentWebhookEvent
from apps.workspaces.application.audit import record_payment_audit
from apps.workspaces.application.permissions import lock_workspace
from apps.workspaces.domain.audit import (
    PAYMENT_FAILED,
    PAYMENT_LATE_FLAGGED,
    PAYMENT_SUCCEEDED,
)


class PaymentWebhookService:
    def __init__(
        self,
        registry: GatewayRegistry,
        secret_store: FernetGatewaySecretStore,
        rate_limiter: PaymentRateLimiter,
        *,
        clock=None,
    ):
        self.registry = registry
        self.secret_store = secret_store
        self.rate_limiter = rate_limiter
        self.clock = clock or timezone.now

    def handle_webhook(
        self,
        *,
        provider: str,
        config_id: UUID,
        raw_body: bytes,
        headers: Mapping[str, str],
        source: str,
        request_id: UUID | str | None,
    ) -> WebhookResultDTO:
        self.rate_limiter.admit_webhook(source=source, config_id=config_id)

        adapter = self.registry.get(provider)
        if not adapter.supports(CAPABILITY_WEBHOOK):
            raise GatewayContractUnverifiedError(provider)
        if not adapter.is_enabled():
            raise GatewayDisabledError(provider)

        # Load config even if inactive so already-initiated attempts can still settle.
        config = MerchantGatewayConfig.objects.filter(pk=config_id, provider=provider).first()
        if config is None:
            raise PaymentConfigNotFoundError

        if connection.in_atomic_block:
            raise RuntimeError("Webhook verification must run outside DB TX.")
        webhook_secret = self.secret_store.decrypt_secret(config.encrypted_webhook_secret)
        verified = adapter.verify_webhook(raw_body, headers, webhook_secret)

        if verified.merchant_ref != config.merchant_ref:
            raise WebhookPayloadMismatchError("Webhook merchant_ref mismatch.")

        # Locate attempt reference without locks to establish strict global lock order.
        candidate = _find_attempt_candidate(config, verified)
        if candidate is None:
            raise PaymentAttemptNotFoundError

        now = self.clock()
        parsed_request_id = _coerce_uuid(request_id)

        with transaction.atomic():
            # Strict global lock order: Workspace -> BillingRecord -> PaymentAttempt -> PaymentWebhookEvent
            lock_workspace(config.workspace_id)
            lock_billing_record_for_settlement(
                workspace_id=config.workspace_id,
                billing_record_id=candidate.billing_record_id,
            )
            attempt = PaymentAttempt.objects.select_for_update().get(
                pk=candidate.id, workspace_id=config.workspace_id
            )

            # Fast duplicate check before mutating state.
            existing = PaymentWebhookEvent.objects.filter(
                provider=verified.provider,
                merchant_ref=verified.merchant_ref,
                event_id=verified.event_id,
            ).first()
            if existing is not None:
                return WebhookResultDTO(
                    received=True, deduplicated=True, outcome=existing.processing_outcome
                )

            action = verify_webhook_against_attempt(
                attempt_provider=attempt.provider,
                attempt_merchant_ref=attempt.merchant_ref,
                attempt_amount_minor=attempt.amount_minor,
                attempt_currency=attempt.currency,
                attempt_status=attempt.status,
                event_provider=verified.provider,
                event_merchant_ref=verified.merchant_ref,
                event_amount_minor=verified.amount_minor,
                event_currency=verified.currency,
                event_status=verified.status,
            )

            if action == "ignored_terminal":
                outcome = "ignored_terminal"
                if not _record_webhook_event(
                    config=config,
                    attempt=attempt,
                    verified=verified,
                    outcome=outcome,
                    received_at=now,
                ):
                    return WebhookResultDTO(received=True, deduplicated=True, outcome=outcome)
                return WebhookResultDTO(received=True, deduplicated=False, outcome=outcome)

            effective_at = max(now, attempt.updated_at)
            if verified.provider_tx_ref and not attempt.provider_tx_ref:
                attempt.provider_tx_ref = verified.provider_tx_ref

            if verified.status == "succeeded":
                if action == "late_success":
                    # A replacement checkout may already reserve the released balance.
                    # Record capture for refund review without applying it to the invoice.
                    late_reason = "success_after_provider_failure"
                else:
                    settlement = apply_payment_settlement(
                        workspace_id=config.workspace_id,
                        billing_record_id=attempt.billing_record_id,
                        settled_minor=attempt.amount_minor,
                        currency=attempt.currency,
                        occurred_at=effective_at,
                        request_id=parsed_request_id,
                        actor_type="webhook",
                        actor_id=config.id,
                    )
                    late_reason = settlement.reason if settlement.late_payment else None
                attempt.status = "succeeded"
                attempt.settled_at = effective_at
                if late_reason:
                    attempt.reconciliation_status = "late_payment_review_required"
                    outcome = "late_payment_flagged"
                    audit_action = PAYMENT_LATE_FLAGGED
                else:
                    outcome = "applied"
                    audit_action = PAYMENT_SUCCEEDED
                attempt.version += 1
                attempt.updated_at = effective_at

                if not _record_webhook_event(
                    config=config,
                    attempt=attempt,
                    verified=verified,
                    outcome=outcome,
                    received_at=now,
                ):
                    transaction.set_rollback(True)
                    return WebhookResultDTO(received=True, deduplicated=True, outcome=outcome)

                attempt.save(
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
                    workspace_id=config.workspace_id,
                    event_type=PAYMENT_SUCCEEDED,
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
                    actor_type="webhook",
                    actor_id=config.id,
                )
                record_payment_audit(
                    config.workspace_id,
                    config.id,
                    action=audit_action,
                    occurred_at=attempt.updated_at,
                    request_id=parsed_request_id,
                    metadata={
                        "payment_attempt_id": str(attempt.id),
                        "billing_record_id": str(attempt.billing_record_id),
                        "provider": attempt.provider,
                        "internal_reference": attempt.internal_reference,
                        "event_id": verified.event_id,
                        "amount_minor": attempt.amount_minor,
                        "currency": attempt.currency,
                        "status": attempt.status,
                        "reconciliation_status": attempt.reconciliation_status,
                        "reason": late_reason,
                        "actor_type": "webhook",
                    },
                )
            else:
                outcome = "applied"
                attempt.status = "failed"
                attempt.failed_at = effective_at
                attempt.failure_code = verified.failure_code or "provider_failed"
                attempt.version += 1
                attempt.updated_at = effective_at

                if not _record_webhook_event(
                    config=config,
                    attempt=attempt,
                    verified=verified,
                    outcome=outcome,
                    received_at=now,
                ):
                    transaction.set_rollback(True)
                    return WebhookResultDTO(received=True, deduplicated=True, outcome=outcome)

                attempt.save(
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
                    workspace_id=config.workspace_id,
                    event_type=PAYMENT_FAILED,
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
                    actor_type="webhook",
                    actor_id=config.id,
                )
                record_payment_audit(
                    config.workspace_id,
                    config.id,
                    action=PAYMENT_FAILED,
                    occurred_at=attempt.updated_at,
                    request_id=parsed_request_id,
                    metadata={
                        "payment_attempt_id": str(attempt.id),
                        "billing_record_id": str(attempt.billing_record_id),
                        "provider": attempt.provider,
                        "internal_reference": attempt.internal_reference,
                        "event_id": verified.event_id,
                        "failure_code": attempt.failure_code,
                        "actor_type": "webhook",
                    },
                )

            return WebhookResultDTO(received=True, deduplicated=False, outcome=outcome)


def _find_attempt_candidate(config: MerchantGatewayConfig, verified) -> PaymentAttempt | None:
    base = PaymentAttempt.objects.filter(
        workspace_id=config.workspace_id,
        provider=config.provider,
        merchant_ref=config.merchant_ref,
    )
    if verified.internal_reference:
        return base.filter(internal_reference=verified.internal_reference).first()
    if verified.provider_tx_ref:
        return base.filter(provider_tx_ref=verified.provider_tx_ref).first()
    return None


def _record_webhook_event(*, config, attempt, verified, outcome: str, received_at) -> bool:
    try:
        with transaction.atomic():
            PaymentWebhookEvent.objects.create(
                workspace_id=config.workspace_id,
                merchant_config=config,
                payment_attempt=attempt,
                provider=verified.provider,
                merchant_ref=verified.merchant_ref,
                event_id=verified.event_id,
                event_type=verified.event_type,
                processing_outcome=outcome,
                received_at=received_at,
            )
            return True
    except IntegrityError:
        return False


def _coerce_uuid(raw) -> UUID | None:
    if raw is None or isinstance(raw, UUID):
        return raw
    try:
        return UUID(str(raw))
    except (ValueError, TypeError):
        return None
