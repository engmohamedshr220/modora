import uuid

from django.db import models


class CustomerIdentityPolicy(models.Model):
    MODE_CHOICES = [
        ("reuse_existing", "reuse_existing"),
        ("allow_distinct", "allow_distinct"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.OneToOneField(
        "workspaces.Workspace",
        on_delete=models.PROTECT,
        related_name="customer_identity_policy",
    )
    mode = models.CharField(max_length=24, choices=MODE_CHOICES, default="reuse_existing")
    match_fields = models.JSONField(default=list)
    allow_guest_booking = models.BooleanField(default=False)
    version = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(mode__in=["reuse_existing", "allow_distinct"]),
                name="cust_policy_valid_mode",
            ),
            models.CheckConstraint(
                condition=models.Q(version__gte=1),
                name="cust_policy_positive_version",
            ),
            models.CheckConstraint(
                condition=models.Q(updated_at__gte=models.F("created_at")),
                name="cust_policy_valid_timestamps",
            ),
        ]

    def __str__(self):
        return f"policy:{self.mode} ({self.workspace_id})"


class Customer(models.Model):
    LOCALE_CHOICES = [
        ("ar", "ar"),
        ("en", "en"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(
        "workspaces.Workspace",
        on_delete=models.PROTECT,
        related_name="customers",
    )
    booking_account = models.ForeignKey(
        "identity.PlatformAccount", on_delete=models.PROTECT, null=True, blank=True
    )
    full_name = models.CharField(max_length=160)
    email = models.CharField(max_length=254, null=True, blank=True)  # noqa: DJ001
    normalized_email = models.CharField(  # noqa: DJ001
        max_length=254, null=True, blank=True, db_index=True
    )
    phone = models.CharField(max_length=32, null=True, blank=True)  # noqa: DJ001
    normalized_phone = models.CharField(  # noqa: DJ001
        max_length=32, null=True, blank=True, db_index=True
    )
    preferred_locale = models.CharField(  # noqa: DJ001
        max_length=8, choices=LOCALE_CHOICES, null=True, blank=True
    )
    notes = models.TextField(default="", blank=True, max_length=2000)
    is_active = models.BooleanField(default=True)
    version = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()

    class Meta:
        indexes = [
            models.Index(
                fields=["workspace", "created_at", "id"],
                name="cust_ws_cursor_idx",
            ),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=("workspace", "booking_account"), name="cust_booking_account_unique"
            ),
            models.CheckConstraint(
                condition=models.Q(preferred_locale__isnull=True)
                | models.Q(preferred_locale__in=["ar", "en"]),
                name="cust_valid_locale",
            ),
            models.CheckConstraint(
                condition=models.Q(version__gte=1),
                name="cust_positive_version",
            ),
            models.CheckConstraint(
                condition=models.Q(updated_at__gte=models.F("created_at")),
                name="cust_valid_timestamps",
            ),
        ]

    def __str__(self):
        return f"customer:{self.id} ({self.workspace_id})"
