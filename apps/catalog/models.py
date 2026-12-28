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
    branch_id = models.UUIDField(null=True, blank=True)
    department_id = models.UUIDField(null=True, blank=True)
    version = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()

    class Meta:
        indexes = [
            models.Index(
                fields=["workspace", "created_at", "id"],
                name="catalog_loc_ws_cursor_idx",
            ),
            models.Index(
                fields=["workspace", "branch_id", "department_id"],
                name="catalog_loc_ws_scope_idx",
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
            models.CheckConstraint(
                condition=models.Q(department_id__isnull=True) | models.Q(branch_id__isnull=False),
                name="catalog_location_scope_hierarchy",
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
    linked_account_id = models.UUIDField(null=True, blank=True)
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
            models.Index(
                fields=["linked_account_id"],
                condition=models.Q(linked_account_id__isnull=False),
                name="catalog_prov_linked_acct_idx",
            ),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "membership_id"],
                condition=models.Q(membership_id__isnull=False),
                name="catalog_provider_unique_member_per_ws",
            ),
            models.CheckConstraint(
                condition=models.Q(linked_account_id__isnull=True)
                | models.Q(membership_id__isnull=False),
                name="catalog_prov_linked_requires_member",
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


class BookableResource(models.Model):
    RESOURCE_TYPE_CHOICES = [
        ("room", "room"),
        ("court", "court"),
        ("equipment", "equipment"),
        ("chair", "chair"),
        ("bay", "bay"),
        ("table", "table"),
        ("other", "other"),
    ]
    STATUS_CHOICES = [
        ("active", "active"),
        ("inactive", "inactive"),
        ("archived", "archived"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(
        "workspaces.Workspace",
        on_delete=models.PROTECT,
        related_name="bookable_resources",
    )
    location = models.ForeignKey(
        "catalog.Location",
        on_delete=models.PROTECT,
        related_name="bookable_resources",
    )
    name = models.JSONField()
    code = models.CharField(max_length=32)
    resource_type = models.CharField(max_length=24, choices=RESOURCE_TYPE_CHOICES)
    description = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default="active")
    branch_id = models.UUIDField(null=True, blank=True)
    department_id = models.UUIDField(null=True, blank=True)
    version = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()

    class Meta:
        indexes = [
            models.Index(
                fields=["workspace", "created_at", "id"],
                name="catalog_res_ws_cursor_idx",
            ),
            models.Index(
                fields=["workspace", "location", "status", "created_at", "id"],
                name="catalog_res_ws_loc_status_idx",
            ),
            models.Index(
                fields=["workspace", "branch_id", "department_id"],
                name="catalog_res_ws_scope_idx",
            ),
            models.Index(
                fields=["workspace", "resource_type", "status"],
                name="catalog_res_ws_type_status_idx",
            ),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "location", "code"],
                name="catalog_resource_unique_loc_code",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    resource_type__in=[
                        "room",
                        "court",
                        "equipment",
                        "chair",
                        "bay",
                        "table",
                        "other",
                    ]
                ),
                name="catalog_resource_valid_type",
            ),
            models.CheckConstraint(
                condition=models.Q(status__in=["active", "inactive", "archived"]),
                name="catalog_resource_valid_status",
            ),
            models.CheckConstraint(
                condition=models.Q(version__gte=1),
                name="catalog_resource_positive_version",
            ),
            models.CheckConstraint(
                condition=models.Q(updated_at__gte=models.F("created_at")),
                name="catalog_resource_valid_timestamps",
            ),
            models.CheckConstraint(
                condition=models.Q(department_id__isnull=True) | models.Q(branch_id__isnull=False),
                name="catalog_resource_scope_hierarchy",
            ),
        ]

    def __str__(self):
        return f"{self.resource_type}:{self.code} ({self.workspace_id})"


class DepartmentProviderAssignment(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(
        "workspaces.Workspace",
        on_delete=models.PROTECT,
        related_name="department_provider_assignments",
    )
    provider = models.ForeignKey(
        "catalog.Provider",
        on_delete=models.PROTECT,
        related_name="department_assignments",
    )
    branch_id = models.UUIDField()
    department_id = models.UUIDField()
    is_primary = models.BooleanField(default=False)
    version = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()

    class Meta:
        indexes = [
            models.Index(
                fields=["workspace", "created_at", "id"],
                name="catalog_dept_prov_ws_cur_idx",
            ),
            models.Index(
                fields=["workspace", "department_id", "created_at", "id"],
                name="catalog_dept_prov_dept_idx",
            ),
            models.Index(
                fields=["workspace", "branch_id", "created_at", "id"],
                name="catalog_dept_prov_branch_idx",
            ),
            models.Index(
                fields=["workspace", "provider", "created_at", "id"],
                name="catalog_dept_prov_prov_idx",
            ),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "provider", "department_id"],
                name="catalog_dept_prov_unique",
            ),
            models.UniqueConstraint(
                fields=["workspace", "provider"],
                condition=models.Q(is_primary=True),
                name="catalog_dept_prov_one_primary",
            ),
            models.CheckConstraint(
                condition=models.Q(version__gte=1),
                name="catalog_dept_prov_pos_version",
            ),
            models.CheckConstraint(
                condition=models.Q(updated_at__gte=models.F("created_at")),
                name="catalog_dept_prov_valid_ts",
            ),
        ]

    def __str__(self):
        return f"dept_assign:{self.id} ({self.workspace_id})"
