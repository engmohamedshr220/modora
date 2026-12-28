import uuid

from django.db import models
from django.db.models import Q

from apps.payments.domain.gateway import SUPPORTED_PROVIDERS
from apps.payments.domain.transitions import (
    ATTEMPT_STATUSES,
    RECONCILIATION_STATUSES,
    REFUND_REASON_CODES,
    REFUND_STATUSES,
    WEBHOOK_OUTCOMES,
)


class MerchantGatewayConfig(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(
        "workspaces.Workspace", on_delete=models.PROTECT, related_name="payment_gateway_configs"
    )
    provider = models.CharField(max_length=32)
    merchant_ref = models.CharField(max_length=128)
    label = models.CharField(max_length=80)
    is_active = models.BooleanField(default=True)
    is_default = models.BooleanField(default=False)
    encrypted_credentials = models.TextField()
    encrypted_webhook_secret = models.TextField()
    webhook_secret_prefix = models.CharField(max_length=16)
    version = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "provider", "merchant_ref"],
                name="pay_gw_cfg_unique_merchant",
            ),
            models.UniqueConstraint(
                fields=["workspace"],
                condition=Q(is_default=True, is_active=True),
                name="pay_gw_cfg_one_default",
            ),
            models.CheckConstraint(
                condition=Q(provider__in=SUPPORTED_PROVIDERS),
                name="pay_gw_cfg_valid_provider",
            ),
            models.CheckConstraint(
                condition=Q(version__gte=1),
                name="pay_gw_cfg_positive_version",
            ),
        ]
        indexes = [
            models.Index(
                fields=["workspace", "is_active", "-created_at"],
                name="pay_gw_cfg_ws_active_idx",
            ),
        ]

    def __str__(self):
        return f"gateway_config:{self.pk} ({self.provider})"


class PaymentAttempt(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(
        "workspaces.Workspace", on_delete=models.PROTECT, related_name="payment_attempts"
    )
    billing_record_id = models.UUIDField(db_index=True)
    merchant_config = models.ForeignKey(
        MerchantGatewayConfig, on_delete=models.PROTECT, related_name="attempts"
    )
    provider = models.CharField(max_length=32)
    merchant_ref = models.CharField(max_length=128)
    internal_reference = models.CharField(max_length=64, unique=True)
    provider_tx_ref = models.CharField(max_length=128, null=True, blank=True)  # noqa: DJ001
    amount_minor = models.BigIntegerField()
    currency = models.CharField(max_length=3)
    status = models.CharField(max_length=16, default="pending")
    reconciliation_status = models.CharField(max_length=32, default="none")
    checkout_url = models.URLField(max_length=2048, null=True, blank=True)  # noqa: DJ001
    failure_code = models.CharField(max_length=64, null=True, blank=True)  # noqa: DJ001
    branch_id = models.UUIDField(null=True, blank=True)
    department_id = models.UUIDField(null=True, blank=True)
    version = models.PositiveIntegerField(default=1)
    initiated_at = models.DateTimeField()
    settled_at = models.DateTimeField(null=True, blank=True)
    failed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["provider", "merchant_ref", "provider_tx_ref"],
                condition=Q(provider_tx_ref__isnull=False),
                name="pay_attempt_unique_provider_tx",
            ),
            models.CheckConstraint(
                condition=Q(provider__in=SUPPORTED_PROVIDERS),
                name="pay_attempt_valid_provider",
            ),
            models.CheckConstraint(
                condition=Q(amount_minor__gt=0),
                name="pay_attempt_positive_amount",
            ),
            models.CheckConstraint(
                condition=Q(status__in=ATTEMPT_STATUSES),
                name="pay_attempt_valid_status",
            ),
            models.CheckConstraint(
                condition=Q(reconciliation_status__in=RECONCILIATION_STATUSES),
                name="pay_attempt_valid_recon",
            ),
            models.CheckConstraint(
                condition=Q(version__gte=1),
                name="pay_attempt_positive_version",
            ),
        ]
        indexes = [
            models.Index(
                fields=["workspace", "billing_record_id", "-created_at"],
                name="pay_attempt_ws_bill_idx",
            ),
            models.Index(
                fields=["workspace", "-created_at", "-id"],
                name="pay_attempt_ws_order_idx",
            ),
            models.Index(
                fields=["status", "initiated_at"],
                name="pay_attempt_status_init_idx",
            ),
            models.Index(
                fields=["workspace", "billing_record_id"],
                include=["amount_minor", "status"],
                condition=Q(status__in=("pending", "unknown")),
                name="pay_attempt_active_bill_idx",
            ),
        ]

    def __str__(self):
        return f"payment_attempt:{self.internal_reference} ({self.status})"


class PaymentWebhookEvent(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(
        "workspaces.Workspace", on_delete=models.PROTECT, related_name="payment_webhook_events"
    )
    merchant_config = models.ForeignKey(
        MerchantGatewayConfig, on_delete=models.PROTECT, related_name="webhook_events"
    )
    payment_attempt = models.ForeignKey(
        PaymentAttempt,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="webhook_events",
    )
    provider = models.CharField(max_length=32)
    merchant_ref = models.CharField(max_length=128)
    event_id = models.CharField(max_length=128)
    event_type = models.CharField(max_length=64)
    processing_outcome = models.CharField(max_length=32)
    received_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["provider", "merchant_ref", "event_id"],
                name="pay_wh_event_unique_id",
            ),
            models.CheckConstraint(
                condition=Q(processing_outcome__in=WEBHOOK_OUTCOMES),
                name="pay_wh_valid_outcome",
            ),
        ]
        indexes = [
            models.Index(
                fields=["workspace", "-received_at"],
                name="pay_wh_ws_received_idx",
            ),
        ]

    def __str__(self):
        return f"payment_webhook:{self.provider}:{self.event_id}"


class Refund(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(
        "workspaces.Workspace", on_delete=models.PROTECT, related_name="payment_refunds"
    )
    payment_attempt = models.ForeignKey(
        PaymentAttempt, on_delete=models.PROTECT, related_name="refunds"
    )
    billing_record_id = models.UUIDField(db_index=True)
    merchant_config = models.ForeignKey(
        MerchantGatewayConfig, on_delete=models.PROTECT, related_name="refunds"
    )
    provider = models.CharField(max_length=32)
    merchant_ref = models.CharField(max_length=128)
    internal_reference = models.CharField(max_length=64, unique=True)
    provider_refund_ref = models.CharField(max_length=128, null=True, blank=True)  # noqa: DJ001
    amount_minor = models.BigIntegerField()
    currency = models.CharField(max_length=3)
    reason_code = models.CharField(max_length=32)
    status = models.CharField(max_length=16, default="pending")
    failure_code = models.CharField(max_length=64, null=True, blank=True)  # noqa: DJ001
    branch_id = models.UUIDField(null=True, blank=True)
    department_id = models.UUIDField(null=True, blank=True)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()
    settled_at = models.DateTimeField(null=True, blank=True)
    failed_at = models.DateTimeField(null=True, blank=True)
    verification_checked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["provider", "merchant_ref", "provider_refund_ref"],
                condition=Q(provider_refund_ref__isnull=False),
                name="pay_refund_unique_provider_ref",
            ),
            models.CheckConstraint(
                condition=Q(provider__in=SUPPORTED_PROVIDERS),
                name="pay_refund_valid_provider",
            ),
            models.CheckConstraint(
                condition=Q(amount_minor__gt=0),
                name="pay_refund_positive_amount",
            ),
            models.CheckConstraint(
                condition=Q(status__in=REFUND_STATUSES),
                name="pay_refund_valid_status",
            ),
            models.CheckConstraint(
                condition=Q(reason_code__in=REFUND_REASON_CODES),
                name="pay_refund_valid_reason",
            ),
        ]
        indexes = [
            models.Index(
                fields=["workspace", "payment_attempt", "-created_at"],
                name="pay_refund_ws_attempt_idx",
            ),
            models.Index(
                fields=["workspace", "billing_record_id", "-created_at"],
                name="pay_refund_ws_bill_idx",
            ),
            models.Index(
                fields=["workspace", "-created_at", "-id"],
                name="pay_refund_ws_order_idx",
            ),
            models.Index(
                fields=["verification_checked_at", "created_at", "id"],
                condition=Q(status__in=("pending", "unknown")),
                name="pay_refund_verification_idx",
            ),
        ]

    def __str__(self):
        return f"refund:{self.internal_reference} ({self.status})"
