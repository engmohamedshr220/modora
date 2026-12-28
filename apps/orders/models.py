import uuid

from django.db import models
from django.db.models import F, Q

from apps.orders.domain.transitions import MENU_ITEM_STATUSES, ORDER_SOURCES, ORDER_STATUSES


class MenuItem(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(
        "workspaces.Workspace",
        on_delete=models.PROTECT,
        related_name="menu_items",
    )
    name_en = models.CharField(max_length=160)
    name_ar = models.CharField(max_length=160)
    description_en = models.TextField(blank=True, default="")
    description_ar = models.TextField(blank=True, default="")
    category_en = models.CharField(max_length=80, blank=True, default="")
    category_ar = models.CharField(max_length=80, blank=True, default="")
    display_order = models.PositiveIntegerField(default=0)
    price_minor = models.BigIntegerField()
    currency = models.CharField(max_length=3)
    status = models.CharField(max_length=16, default="draft")
    is_available = models.BooleanField(default=True)
    location_id = models.UUIDField(null=True, blank=True)
    branch_id = models.UUIDField(null=True, blank=True)
    department_id = models.UUIDField(null=True, blank=True)
    version = models.PositiveIntegerField(default=1)
    published_at = models.DateTimeField(null=True, blank=True)
    archived_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()

    class Meta:
        indexes = [
            models.Index(
                fields=["workspace", "status", "display_order", "created_at", "id"],
                name="menu_item_ws_public_idx",
            ),
            models.Index(
                fields=["workspace", "display_order", "created_at", "id"],
                name="menu_item_ws_order_idx",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(status__in=MENU_ITEM_STATUSES),
                name="menu_item_valid_status",
            ),
            models.CheckConstraint(
                condition=Q(price_minor__gte=0),
                name="menu_item_nonneg_price",
            ),
            models.CheckConstraint(
                condition=Q(version__gte=1),
                name="menu_item_positive_version",
            ),
            models.CheckConstraint(
                condition=Q(department_id__isnull=True) | Q(branch_id__isnull=False),
                name="menu_item_dept_requires_branch",
            ),
            models.CheckConstraint(
                condition=Q(updated_at__gte=F("created_at")),
                name="menu_item_valid_timestamps",
            ),
        ]

    def __str__(self):
        return f"menu-item:{self.pk} ({self.workspace_id})"


class OrderSequence(models.Model):
    workspace = models.OneToOneField(
        "workspaces.Workspace",
        on_delete=models.PROTECT,
        primary_key=True,
        related_name="order_sequence",
    )
    next_number = models.PositiveBigIntegerField(default=1)
    updated_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(next_number__gte=1),
                name="order_seq_positive_next",
            ),
        ]

    def __str__(self):
        return f"order-sequence:{self.pk}"


class Order(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(
        "workspaces.Workspace",
        on_delete=models.PROTECT,
        related_name="orders",
    )
    order_number = models.CharField(max_length=32)
    status = models.CharField(max_length=16, default="submitted")
    source = models.CharField(max_length=16)
    currency = models.CharField(max_length=3)
    subtotal_minor = models.BigIntegerField()
    total_minor = models.BigIntegerField()
    item_count = models.PositiveIntegerField()
    customer_id = models.UUIDField(null=True, blank=True, db_index=True)
    guest_name = models.CharField(max_length=120, blank=True, default="")
    guest_phone = models.CharField(max_length=32, blank=True, default="")
    guest_email = models.CharField(max_length=254, blank=True, default="")
    notes = models.TextField(blank=True, default="")
    location_id = models.UUIDField(null=True, blank=True)
    branch_id = models.UUIDField(null=True, blank=True)
    department_id = models.UUIDField(null=True, blank=True)
    billing_record_id = models.UUIDField(null=True, blank=True)
    public_status_token_digest = models.CharField(max_length=64, null=True, blank=True)  # noqa: DJ001
    public_account_id = models.UUIDField(null=True, blank=True)
    submitted_at = models.DateTimeField()
    confirmed_at = models.DateTimeField(null=True, blank=True)
    preparing_at = models.DateTimeField(null=True, blank=True)
    ready_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancellation_reason = models.CharField(max_length=200, blank=True, default="")
    version = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()

    class Meta:
        indexes = [
            models.Index(
                fields=["workspace", "public_account_id", "-submitted_at", "-id"],
                condition=Q(public_account_id__isnull=False),
                name="order_public_account_idx",
            ),
            models.Index(
                fields=["workspace", "-created_at", "-id"],
                name="order_ws_order_idx",
            ),
            models.Index(
                fields=["workspace", "status", "-created_at", "-id"],
                name="order_ws_status_idx",
            ),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "order_number"],
                name="order_unique_number",
            ),
            models.CheckConstraint(
                condition=Q(status__in=ORDER_STATUSES),
                name="order_valid_status",
            ),
            models.CheckConstraint(
                condition=Q(source__in=ORDER_SOURCES),
                name="order_valid_source",
            ),
            models.CheckConstraint(
                condition=Q(
                    subtotal_minor__gte=0,
                    total_minor__gte=0,
                    item_count__gte=1,
                ),
                name="order_nonneg_amounts",
            ),
            models.CheckConstraint(
                condition=Q(total_minor=F("subtotal_minor")),
                name="order_total_equals_subtotal",
            ),
            models.CheckConstraint(
                condition=Q(version__gte=1),
                name="order_positive_version",
            ),
            models.CheckConstraint(
                condition=Q(department_id__isnull=True) | Q(branch_id__isnull=False),
                name="order_dept_requires_branch",
            ),
            models.CheckConstraint(
                condition=Q(updated_at__gte=F("created_at")),
                name="order_valid_timestamps",
            ),
            models.CheckConstraint(
                condition=(
                    (Q(source="public") & Q(public_status_token_digest__isnull=False))
                    | (~Q(source="public") & Q(public_status_token_digest__isnull=True))
                ),
                name="order_public_token_shape",
            ),
            models.CheckConstraint(
                condition=Q(public_account_id__isnull=True) | Q(source="public"),
                name="order_public_account_shape",
            ),
        ]

    def __str__(self):
        return f"order:{self.pk} ({self.order_number})"


class OrderLineItem(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    order = models.ForeignKey(
        Order,
        on_delete=models.CASCADE,
        related_name="line_items",
    )
    menu_item_id = models.UUIDField()
    name_en_snapshot = models.CharField(max_length=160)
    name_ar_snapshot = models.CharField(max_length=160)
    unit_price_minor_snapshot = models.BigIntegerField()
    quantity = models.PositiveIntegerField()
    line_total_minor = models.BigIntegerField()
    currency = models.CharField(max_length=3)
    sort_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["sort_order", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["order", "menu_item_id"],
                name="order_line_unique_item",
            ),
            models.CheckConstraint(
                condition=Q(
                    quantity__gte=1,
                    unit_price_minor_snapshot__gte=0,
                    line_total_minor__gte=0,
                ),
                name="order_line_valid_amounts",
            ),
            models.CheckConstraint(
                condition=Q(line_total_minor=F("unit_price_minor_snapshot") * F("quantity")),
                name="order_line_total_equation",
            ),
        ]

    def __str__(self):
        return f"order-line:{self.pk}"
