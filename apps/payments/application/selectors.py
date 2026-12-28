"""O(1) query-count scoped reads for gateway configs, payment attempts, and refunds."""

from uuid import UUID

from django.db.models import Q

from apps.payments.application.ports import (
    CursorPage,
    GatewayConfigDTO,
    PaymentAttemptDTO,
    RefundDTO,
    utc_iso,
)
from apps.payments.domain.errors import (
    PaymentAttemptNotFoundError,
    PaymentConfigNotFoundError,
    PaymentValidationError,
    RefundNotFoundError,
)
from apps.payments.infrastructure.cursors import PaymentAttemptCursors, RefundCursors
from apps.payments.models import MerchantGatewayConfig, PaymentAttempt, Refund
from apps.workspaces.application.permissions import ActorScope, scope_location_filter


def gateway_config_to_dto(config: MerchantGatewayConfig) -> GatewayConfigDTO:
    return GatewayConfigDTO(
        id=config.id,
        provider=config.provider,
        merchant_ref=config.merchant_ref,
        label=config.label,
        is_active=config.is_active,
        is_default=config.is_default,
        has_credentials=bool(config.encrypted_credentials),
        webhook_secret_prefix=config.webhook_secret_prefix,
        version=config.version,
        created_at=utc_iso(config.created_at),
        updated_at=utc_iso(config.updated_at),
    )


def attempt_to_dto(attempt: PaymentAttempt) -> PaymentAttemptDTO:
    return PaymentAttemptDTO(
        id=attempt.id,
        billing_record_id=attempt.billing_record_id,
        gateway_config_id=attempt.merchant_config_id,
        provider=attempt.provider,
        merchant_ref=attempt.merchant_ref,
        internal_reference=attempt.internal_reference,
        provider_tx_ref=attempt.provider_tx_ref,
        amount_minor=attempt.amount_minor,
        currency=attempt.currency,
        status=attempt.status,
        reconciliation_status=attempt.reconciliation_status,
        checkout_url=attempt.checkout_url,
        failure_code=attempt.failure_code,
        version=attempt.version,
        initiated_at=utc_iso(attempt.initiated_at),
        settled_at=utc_iso(attempt.settled_at),
        failed_at=utc_iso(attempt.failed_at),
        created_at=utc_iso(attempt.created_at),
        updated_at=utc_iso(attempt.updated_at),
    )


def refund_to_dto(refund: Refund) -> RefundDTO:
    return RefundDTO(
        id=refund.id,
        payment_attempt_id=refund.payment_attempt_id,
        billing_record_id=refund.billing_record_id,
        provider=refund.provider,
        merchant_ref=refund.merchant_ref,
        internal_reference=refund.internal_reference,
        provider_refund_ref=refund.provider_refund_ref,
        amount_minor=refund.amount_minor,
        currency=refund.currency,
        reason_code=refund.reason_code,
        status=refund.status,
        failure_code=refund.failure_code,
        created_at=utc_iso(refund.created_at),
        settled_at=utc_iso(refund.settled_at),
        failed_at=utc_iso(refund.failed_at),
        updated_at=utc_iso(refund.updated_at),
    )


def list_gateway_configs(workspace_id: UUID) -> list[GatewayConfigDTO]:
    configs = MerchantGatewayConfig.objects.filter(workspace_id=workspace_id).order_by(
        "-is_default", "-is_active", "-created_at", "-id"
    )[:100]
    return [gateway_config_to_dto(cfg) for cfg in configs]


def get_gateway_config(workspace_id: UUID, config_id: UUID) -> GatewayConfigDTO:
    config = MerchantGatewayConfig.objects.filter(pk=config_id, workspace_id=workspace_id).first()
    if config is None:
        raise PaymentConfigNotFoundError
    return gateway_config_to_dto(config)


def get_attempt(workspace_id: UUID, attempt_id: UUID, scope: ActorScope) -> PaymentAttemptDTO:
    attempt = (
        PaymentAttempt.objects.filter(pk=attempt_id, workspace_id=workspace_id)
        .filter(scope_location_filter(scope))
        .first()
    )
    if attempt is None:
        raise PaymentAttemptNotFoundError
    return attempt_to_dto(attempt)


def list_attempts(
    workspace_id: UUID,
    scope: ActorScope,
    *,
    limit: int = 25,
    cursor: str | None = None,
    billing_record_id: UUID | None = None,
    status: str | None = None,
    reconciliation_status: str | None = None,
) -> CursorPage:
    codec = PaymentAttemptCursors()
    queryset = PaymentAttempt.objects.filter(workspace_id=workspace_id).filter(
        scope_location_filter(scope)
    )
    if billing_record_id is not None:
        queryset = queryset.filter(billing_record_id=billing_record_id)
    if status is not None:
        queryset = queryset.filter(status=status)
    if reconciliation_status is not None:
        queryset = queryset.filter(reconciliation_status=reconciliation_status)

    direction = None
    if cursor is not None:
        try:
            direction, anchor_ts, anchor_id = codec.decode(cursor, workspace_id)
        except ValueError as error:
            raise PaymentValidationError([("cursor", "invalid")]) from error
        if direction == "next":
            queryset = queryset.filter(
                Q(created_at__lt=anchor_ts) | Q(created_at=anchor_ts, id__lt=anchor_id)
            ).order_by("-created_at", "-id")
        else:
            queryset = queryset.filter(
                Q(created_at__gt=anchor_ts) | Q(created_at=anchor_ts, id__gt=anchor_id)
            ).order_by("created_at", "id")
    else:
        queryset = queryset.order_by("-created_at", "-id")

    rows = list(queryset[: limit + 1])
    has_more = len(rows) > limit
    rows = rows[:limit]
    if direction == "previous":
        rows.reverse()

    next_cursor = None
    prev_cursor = None
    if rows:
        has_next = has_more if direction != "previous" else True
        has_prev = (direction == "next") or (direction == "previous" and has_more)
        if direction == "next":
            has_next = has_more
        if direction is None:
            has_prev = False
        if has_next:
            last = rows[-1]
            next_cursor = codec.encode(workspace_id, "next", last.created_at, last.id)
        if has_prev:
            first = rows[0]
            prev_cursor = codec.encode(workspace_id, "previous", first.created_at, first.id)

    return CursorPage(
        results=[attempt_to_dto(row).to_dict() for row in rows],
        next_cursor=next_cursor,
        previous_cursor=prev_cursor,
    )


def get_refund(workspace_id: UUID, refund_id: UUID, scope: ActorScope) -> RefundDTO:
    refund = (
        Refund.objects.filter(pk=refund_id, workspace_id=workspace_id)
        .filter(scope_location_filter(scope))
        .first()
    )
    if refund is None:
        raise RefundNotFoundError
    return refund_to_dto(refund)


def list_refunds(
    workspace_id: UUID,
    scope: ActorScope,
    *,
    limit: int = 25,
    cursor: str | None = None,
    payment_attempt_id: UUID | None = None,
    billing_record_id: UUID | None = None,
    status: str | None = None,
) -> CursorPage:
    codec = RefundCursors()
    queryset = Refund.objects.filter(workspace_id=workspace_id).filter(scope_location_filter(scope))
    if payment_attempt_id is not None:
        queryset = queryset.filter(payment_attempt_id=payment_attempt_id)
    if billing_record_id is not None:
        queryset = queryset.filter(billing_record_id=billing_record_id)
    if status is not None:
        queryset = queryset.filter(status=status)

    direction = None
    if cursor is not None:
        try:
            direction, anchor_ts, anchor_id = codec.decode(cursor, workspace_id)
        except ValueError as error:
            raise PaymentValidationError([("cursor", "invalid")]) from error
        if direction == "next":
            queryset = queryset.filter(
                Q(created_at__lt=anchor_ts) | Q(created_at=anchor_ts, id__lt=anchor_id)
            ).order_by("-created_at", "-id")
        else:
            queryset = queryset.filter(
                Q(created_at__gt=anchor_ts) | Q(created_at=anchor_ts, id__gt=anchor_id)
            ).order_by("created_at", "id")
    else:
        queryset = queryset.order_by("-created_at", "-id")

    rows = list(queryset[: limit + 1])
    has_more = len(rows) > limit
    rows = rows[:limit]
    if direction == "previous":
        rows.reverse()

    next_cursor = None
    prev_cursor = None
    if rows:
        has_next = has_more if direction != "previous" else True
        has_prev = (direction == "next") or (direction == "previous" and has_more)
        if direction is None:
            has_prev = False
        if has_next:
            last = rows[-1]
            next_cursor = codec.encode(workspace_id, "next", last.created_at, last.id)
        if has_prev:
            first = rows[0]
            prev_cursor = codec.encode(workspace_id, "previous", first.created_at, first.id)

    return CursorPage(
        results=[refund_to_dto(row).to_dict() for row in rows],
        next_cursor=next_cursor,
        previous_cursor=prev_cursor,
    )
