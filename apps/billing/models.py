import uuid

from django.db import models
from django.db.models import F, Q

from apps.billing.domain.transitions import BILLING_STATUSES, PAYABLE_REF_TYPES, RECORD_TYPES


class BillingSequence(models.Model):
    workspace = models.OneToOneField(
        "workspaces.Workspace",
        on_delete=models.PROTECT,
        primary_key=True,
        related_name="billing_sequence",
    )
    next_number = models.PositiveBigIntegerField(default=1)
    updated_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(next_number__gte=1),
                name="bill_seq_positive_next",
            ),
        ]

    def __str__(self):
        return f"billing-sequence:{self.pk}"


class BillingRecord(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(
        "workspaces.Workspace",
        on_delete=models.PROTECT,
        related_name="billing_records",
    )
    record_type = models.CharField(max_length=16)
    invoice_number = models.CharField(max_length=32, null=True, blank=True)  # noqa: DJ001
    status = models.CharField(max_length=16, default="draft")
    currency = models.CharField(max_length=3)
    title_en = models.CharField(max_length=160, null=True, blank=True)  # noqa: DJ001
    title_ar = models.CharField(max_length=160, null=True, blank=True)  # noqa: DJ001
    subtotal_minor = models.BigIntegerField()
    tax_minor = models.BigIntegerField(default=0)
    discount_minor = models.BigIntegerField(default=0)
    total_minor = models.BigIntegerField()
    paid_minor = models.BigIntegerField(default=0)
    refunded_minor = models.BigIntegerField(default=0)
    customer_id = models.UUIDField(null=True, blank=True, db_index=True)
    branch_id = models.UUIDField(null=True, blank=True)
    department_id = models.UUIDField(null=True, blank=True)
    payable_ref_type = models.CharField(max_length=32, null=True, blank=True)  # noqa: DJ001
    payable_ref_id = models.UUIDField(null=True, blank=True)
    reference_record_id = models.UUIDField(null=True, blank=True, db_index=True)
    due_at = models.DateTimeField(null=True, blank=True)
    issued_at = models.DateTimeField(null=True, blank=True)
    voided_at = models.DateTimeField(null=True, blank=True)
    version = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()

    class Meta:
        indexes = [
            models.Index(
                fields=["workspace", "-created_at", "-id"],
                name="bill_rec_ws_order_idx",
            ),
            models.Index(
                fields=["workspace", "status", "-created_at"],
                name="bill_rec_ws_status_idx",
            ),
            models.Index(
                fields=["workspace", "record_type", "-created_at"],
                name="bill_rec_ws_type_idx",
            ),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "invoice_number"],
                condition=Q(invoice_number__isnull=False),
                name="bill_rec_unique_number",
            ),
            models.CheckConstraint(
                condition=Q(record_type__in=RECORD_TYPES),
                name="bill_rec_valid_type",
            ),
            models.CheckConstraint(
                condition=Q(status__in=BILLING_STATUSES),
                name="bill_rec_valid_status",
            ),
            models.CheckConstraint(
                condition=(
                    Q(payable_ref_type__isnull=True) | Q(payable_ref_type__in=PAYABLE_REF_TYPES)
                ),
                name="bill_rec_valid_payable_ref",
            ),
            models.CheckConstraint(
                condition=Q(
                    subtotal_minor__gte=0,
                    tax_minor__gte=0,
                    discount_minor__gte=0,
                    total_minor__gte=0,
                    paid_minor__gte=0,
                    refunded_minor__gte=0,
                ),
                name="bill_rec_nonnegative_amounts",
            ),
            models.CheckConstraint(
                condition=Q(total_minor=F("subtotal_minor") + F("tax_minor") - F("discount_minor")),
                name="bill_rec_total_equation",
            ),
            models.CheckConstraint(
                condition=Q(paid_minor__lte=F("total_minor")),
                name="bill_rec_paid_lte_total",
            ),
            models.CheckConstraint(
                condition=Q(refunded_minor__lte=F("paid_minor")),
                name="bill_rec_refunded_lte_paid",
            ),
            models.CheckConstraint(
                condition=Q(version__gte=1),
                name="bill_rec_positive_version",
            ),
            models.CheckConstraint(
                condition=Q(department_id__isnull=True) | Q(branch_id__isnull=False),
                name="bill_rec_dept_requires_branch",
            ),
            models.CheckConstraint(
                condition=Q(updated_at__gte=F("created_at")),
                name="bill_rec_valid_timestamps",
            ),
        ]

    def __str__(self):
        return f"billing-record:{self.pk} ({self.workspace_id})"


class BillingLineItem(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    billing_record = models.ForeignKey(
        BillingRecord,
        on_delete=models.CASCADE,
        related_name="line_items",
    )
    description = models.CharField(max_length=200)
    description_ar = models.CharField(max_length=200, null=True, blank=True)  # noqa: DJ001
    quantity = models.PositiveIntegerField()
    unit_amount_minor = models.BigIntegerField()
    line_total_minor = models.BigIntegerField()
    sort_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["sort_order", "id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(
                    quantity__gte=1,
                    unit_amount_minor__gte=0,
                    line_total_minor__gte=0,
                ),
                name="bill_line_valid_amounts",
            ),
        ]

    def __str__(self):
        return f"billing-line:{self.pk}"
