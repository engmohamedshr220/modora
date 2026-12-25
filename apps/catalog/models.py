import uuid

from django.db import models


class ProfessionalProfile(models.Model):
    STATUS_CHOICES = [
        ("draft", "draft"),
        ("published", "published"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.OneToOneField(
        "workspaces.Workspace",
        on_delete=models.PROTECT,
        related_name="professional_profile",
    )
    slug = models.CharField(max_length=64, unique=True)
    display_name = models.JSONField()
    headline = models.JSONField(default=dict, blank=True)
    bio = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default="draft")
    published_at = models.DateTimeField(null=True, blank=True)
    version = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(status__in=["draft", "published"]),
                name="catalog_profile_valid_status",
            ),
            models.CheckConstraint(
                condition=models.Q(version__gte=1),
                name="catalog_profile_positive_version",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(status="draft", published_at__isnull=True)
                    | models.Q(status="published", published_at__isnull=False)
                ),
                name="catalog_profile_published_at_matches_status",
            ),
            models.CheckConstraint(
                condition=models.Q(updated_at__gte=models.F("created_at")),
                name="catalog_profile_valid_timestamps",
            ),
        ]

    def __str__(self):
        return f"{self.slug} ({self.workspace_id})"


class Location(models.Model):
    KIND_CHOICES = [
        ("physical", "physical"),
        ("virtual", "virtual"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(
        "workspaces.Workspace",
        on_delete=models.PROTECT,
        related_name="locations",
    )
    name = models.JSONField()
    kind = models.CharField(max_length=16, choices=KIND_CHOICES)
    time_zone = models.CharField(max_length=64)
    address = models.JSONField(null=True, blank=True)
    meeting_instructions = models.JSONField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    is_public = models.BooleanField(default=True)
    version = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()

    class Meta:
        indexes = [
            models.Index(
                fields=["workspace", "created_at", "id"],
                name="catalog_loc_ws_cursor_idx",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(kind__in=["physical", "virtual"]),
                name="catalog_location_valid_kind",
            ),
            models.CheckConstraint(
                condition=models.Q(version__gte=1),
                name="catalog_location_positive_version",
            ),
            models.CheckConstraint(
                condition=models.Q(updated_at__gte=models.F("created_at")),
                name="catalog_location_valid_timestamps",
            ),
        ]

    def __str__(self):
        return f"{self.kind}:{self.id} ({self.workspace_id})"


class Service(models.Model):
    BOOKING_MODEL_CHOICES = [
        ("appointment", "appointment"),
        ("capacity", "capacity"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(
        "workspaces.Workspace",
        on_delete=models.PROTECT,
        related_name="services",
    )
    name = models.JSONField()
    description = models.JSONField(default=dict, blank=True)
    booking_model = models.CharField(
        max_length=16, choices=BOOKING_MODEL_CHOICES, default="appointment"
    )
    duration_minutes = models.PositiveIntegerField()
    price_amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    currency = models.CharField(max_length=3)
    is_active = models.BooleanField(default=True)
    is_public = models.BooleanField(default=True)
    version = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()

    class Meta:
        indexes = [
            models.Index(
                fields=["workspace", "created_at", "id"],
                name="catalog_svc_ws_cursor_idx",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(booking_model__in=["appointment", "capacity"]),
                name="catalog_service_valid_booking_model",
            ),
            models.CheckConstraint(
                condition=models.Q(duration_minutes__gte=5, duration_minutes__lte=1440),
                name="catalog_service_valid_duration",
            ),
            models.CheckConstraint(
                condition=models.Q(price_amount__isnull=True) | models.Q(price_amount__gte=0),
                name="catalog_service_non_negative_price",
            ),
            models.CheckConstraint(
                condition=models.Q(version__gte=1),
                name="catalog_service_positive_version",
            ),
            models.CheckConstraint(
                condition=models.Q(updated_at__gte=models.F("created_at")),
                name="catalog_service_valid_timestamps",
            ),
        ]

    def __str__(self):
        return f"{self.booking_model}:{self.id} ({self.workspace_id})"


class Provider(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(
        "workspaces.Workspace",
        on_delete=models.PROTECT,
        related_name="providers",
    )
    membership_id = models.UUIDField(null=True, blank=True)
    display_name = models.JSONField()
    is_active = models.BooleanField(default=True)
    version = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()

    class Meta:
        indexes = [
            models.Index(
                fields=["workspace", "created_at", "id"],
                name="catalog_prov_ws_cursor_idx",
            ),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "membership_id"],
                condition=models.Q(membership_id__isnull=False),
                name="catalog_provider_unique_member_per_ws",
            ),
            models.CheckConstraint(
                condition=models.Q(version__gte=1),
                name="catalog_provider_positive_version",
            ),
            models.CheckConstraint(
                condition=models.Q(updated_at__gte=models.F("created_at")),
                name="catalog_provider_valid_timestamps",
            ),
        ]

    def __str__(self):
        return f"provider:{self.id} ({self.workspace_id})"


class ProviderAssignment(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(
        "workspaces.Workspace",
        on_delete=models.PROTECT,
        related_name="provider_assignments",
    )
    provider = models.ForeignKey(
        "catalog.Provider",
        on_delete=models.PROTECT,
        related_name="assignments",
    )
    service = models.ForeignKey(
        "catalog.Service",
        on_delete=models.PROTECT,
        related_name="provider_assignments",
    )
    location = models.ForeignKey(
        "catalog.Location",
        on_delete=models.PROTECT,
        related_name="provider_assignments",
    )
    created_at = models.DateTimeField()

    class Meta:
        indexes = [
            models.Index(
                fields=["workspace", "created_at", "id"],
                name="catalog_assign_ws_cursor_idx",
            ),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "provider", "service", "location"],
                name="catalog_assign_unique_tuple",
            ),
        ]

    def __str__(self):
        return f"assign:{self.id} ({self.workspace_id})"


class ProviderSchedule(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey("workspaces.Workspace", on_delete=models.PROTECT)
    provider = models.ForeignKey(Provider, on_delete=models.PROTECT)
    location = models.ForeignKey(Location, on_delete=models.PROTECT)
    weekly_hours = models.JSONField(default=list)
    weekly_breaks = models.JSONField(default=list)
    version = models.PositiveIntegerField(default=1)
    updated_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "provider", "location"], name="catalog_weekly_schedule_pair"
            ),
            models.CheckConstraint(
                condition=models.Q(version__gte=1), name="catalog_schedule_positive_version"
            ),
        ]

    def __str__(self):
        return f"schedule:{self.id} ({self.workspace_id})"


class ScheduleException(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey("workspaces.Workspace", on_delete=models.PROTECT)
    location = models.ForeignKey(Location, on_delete=models.PROTECT)
    provider = models.ForeignKey(Provider, null=True, on_delete=models.PROTECT)
    local_date = models.DateField()
    mode = models.CharField(max_length=8)
    hours = models.JSONField(default=list)
    version = models.PositiveIntegerField(default=1)
    updated_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "location", "local_date"],
                condition=models.Q(provider__isnull=True),
                name="catalog_location_day_unique",
            ),
            models.UniqueConstraint(
                fields=["workspace", "location", "provider", "local_date"],
                condition=models.Q(provider__isnull=False),
                name="catalog_provider_day_unique",
            ),
            models.CheckConstraint(
                condition=models.Q(version__gte=1), name="catalog_day_positive_version"
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(mode__in=["closed", "inherit"], hours=[])
                    | (models.Q(mode="custom", provider__isnull=False) & ~models.Q(hours=[]))
                ),
                name="catalog_day_valid_mode",
            ),
        ]

    def __str__(self):
        return f"schedule exception:{self.id} ({self.workspace_id})"
