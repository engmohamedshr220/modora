from uuid import uuid4

from django.db import models
from django.db.models import F, Q, Value
from django.db.models.lookups import LessThanOrEqual

from apps.booking.domain.availability import MAX_OCCUPIED_SPAN
from apps.booking.domain.policies import MAX_BUFFER, MAX_POLICY_WINDOW


class BookingPolicy(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    workspace = models.OneToOneField("workspaces.Workspace", on_delete=models.PROTECT)
    buffer_before_minutes = models.PositiveSmallIntegerField(default=0)
    buffer_after_minutes = models.PositiveSmallIntegerField(default=0)
    public_booking_enabled = models.BooleanField(default=False)
    approval_required = models.BooleanField(default=True)
    approval_timeout_minutes = models.PositiveSmallIntegerField(null=True)
    public_change_cutoff_minutes = models.PositiveSmallIntegerField(null=True)
    version = models.PositiveIntegerField(default=1)
    updated_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(
                    buffer_before_minutes__lte=MAX_BUFFER, buffer_after_minutes__lte=MAX_BUFFER
                ),
                name="booking_policy_buffer_limits",
            ),
            models.CheckConstraint(
                condition=Q(
                    approval_timeout_minutes__range=(1, MAX_POLICY_WINDOW),
                    public_change_cutoff_minutes__lte=MAX_POLICY_WINDOW,
                ),
                name="booking_policy_window_limits",
            ),
            models.CheckConstraint(
                condition=Q(public_booking_enabled=False)
                | (
                    Q(public_change_cutoff_minutes__isnull=False)
                    & (Q(approval_required=False) | Q(approval_timeout_minutes__isnull=False))
                ),
                name="booking_policy_public_prereqs",
            ),
            models.CheckConstraint(
                condition=Q(version__gte=1), name="booking_policy_positive_version"
            ),
        ]

    def __str__(self):
        return f"booking policy ({self.workspace_id})"


class AppointmentBuffer(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    workspace = models.ForeignKey("workspaces.Workspace", on_delete=models.PROTECT)
    service = models.ForeignKey("catalog.Service", on_delete=models.PROTECT)
    buffer_before_minutes = models.PositiveSmallIntegerField(null=True)
    buffer_after_minutes = models.PositiveSmallIntegerField(null=True)
    version = models.PositiveIntegerField(default=1)
    updated_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("workspace", "service"), name="booking_service_buffer_unique"
            ),
            models.CheckConstraint(
                condition=Q(buffer_before_minutes__isnull=True, buffer_after_minutes__isnull=True)
                | Q(
                    buffer_before_minutes__isnull=False,
                    buffer_after_minutes__isnull=False,
                    buffer_before_minutes__lte=MAX_BUFFER,
                    buffer_after_minutes__lte=MAX_BUFFER,
                ),
                name="booking_service_buffer_limits",
            ),
            models.CheckConstraint(
                condition=Q(version__gte=1), name="booking_buffer_positive_version"
            ),
        ]

    def __str__(self):
        return f"service buffer ({self.workspace_id}, {self.service_id})"


class Appointment(models.Model):
    class Status(models.TextChoices):
        REQUESTED = "requested"
        CONFIRMED = "confirmed"
        CHECKED_IN = "checked_in"
        COMPLETED = "completed"
        NO_SHOW = "no_show"
        CANCELLED = "cancelled"
        DECLINED = "declined"
        EXPIRED = "expired"

    class Source(models.TextChoices):
        LEGACY = "legacy"
        DASHBOARD = "dashboard"
        API = "api"
        PUBLIC = "public"

    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    workspace = models.ForeignKey("workspaces.Workspace", on_delete=models.PROTECT)
    service = models.ForeignKey("catalog.Service", on_delete=models.PROTECT)
    customer = models.ForeignKey("customers.Customer", on_delete=models.PROTECT, null=True)
    booked_by_account = models.ForeignKey(
        "identity.PlatformAccount", on_delete=models.PROTECT, null=True
    )
    guest_full_name = models.CharField(max_length=160, null=True)  # noqa: DJ001
    guest_email = models.CharField(max_length=254, null=True)  # noqa: DJ001
    guest_access_digest = models.CharField(max_length=64, null=True)  # noqa: DJ001
    time_zone = models.CharField(max_length=64, default="UTC")
    source = models.CharField(max_length=16, choices=Source, default=Source.LEGACY)
    provider = models.ForeignKey("catalog.Provider", on_delete=models.PROTECT)
    location = models.ForeignKey("catalog.Location", on_delete=models.PROTECT)
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    occupied_start = models.DateTimeField()
    occupied_end = models.DateTimeField()
    status = models.CharField(max_length=16, choices=Status)
    approval_expires_at = models.DateTimeField(null=True)
    version = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()

    class Meta:
        indexes = [
            models.Index(
                fields=("workspace", "provider", "occupied_start"),
                name="booking_appointment_occupancy",
            ),
            models.Index(
                fields=("provider", "occupied_start"),
                name="booking_appt_prov_occ_idx",
            ),
            models.Index(
                fields=("workspace", "created_at", "id"),
                name="booking_appt_ws_cursor_idx",
            ),
            models.Index(
                fields=("workspace", "starts_at", "id"),
                name="booking_appt_ws_starts_idx",
            ),
            models.Index(
                fields=("workspace", "customer", "created_at", "id"),
                name="booking_appt_ws_cust_idx",
            ),
            models.Index(
                fields=("workspace", "occupied_start", "id"),
                name="booking_appt_ws_occ_idx",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(
                    occupied_start__lte=models.F("starts_at"),
                    starts_at__lt=models.F("ends_at"),
                    ends_at__lte=models.F("occupied_end"),
                ),
                name="booking_appointment_time_bounds",
            ),
            models.CheckConstraint(
                condition=LessThanOrEqual(
                    F("occupied_end") - F("occupied_start"), Value(MAX_OCCUPIED_SPAN)
                ),
                name="booking_appointment_occupied_span",
            ),
            models.CheckConstraint(
                condition=Q(
                    status__in=(
                        "requested",
                        "confirmed",
                        "checked_in",
                        "completed",
                        "no_show",
                        "cancelled",
                        "declined",
                        "expired",
                    ),
                ),
                name="booking_appointment_status",
            ),
            models.CheckConstraint(
                condition=~Q(status="requested")
                | Q(
                    approval_expires_at__isnull=False,
                    approval_expires_at__lte=models.F("starts_at"),
                ),
                name="booking_appointment_deadline",
            ),
            models.CheckConstraint(
                condition=Q(source__in=("legacy", "dashboard", "api", "public")),
                name="booking_appointment_source",
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        source="public",
                        booked_by_account__isnull=True,
                        customer__isnull=True,
                        guest_full_name__isnull=False,
                        guest_access_digest__isnull=False,
                    )
                    & ~Q(guest_full_name="")
                    & Q(guest_access_digest__regex=r"^[0-9a-f]{64}$")
                )
                | (
                    Q(
                        guest_full_name__isnull=True,
                        guest_email__isnull=True,
                        guest_access_digest__isnull=True,
                    )
                    & (
                        Q(source="public", booked_by_account__isnull=False, customer__isnull=False)
                        | (~Q(source="public") & Q(booked_by_account__isnull=True))
                    )
                ),
                name="booking_appointment_public_identity",
            ),
            models.CheckConstraint(condition=Q(version__gte=1), name="booking_appointment_version"),
            models.CheckConstraint(
                condition=Q(updated_at__gte=models.F("created_at")),
                name="booking_appointment_updated",
            ),
        ]

    def __str__(self):
        return f"appointment ({self.workspace_id}, {self.pk})"


class AppointmentResource(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    workspace = models.ForeignKey("workspaces.Workspace", on_delete=models.PROTECT)
    appointment = models.ForeignKey(
        Appointment, on_delete=models.PROTECT, related_name="resource_links"
    )
    resource_id = models.UUIDField()

    class Meta:
        indexes = [
            models.Index(
                fields=("workspace", "resource_id", "appointment"),
                name="booking_appt_res_ws_res_idx",
            ),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=("appointment", "resource_id"),
                name="booking_appt_res_unique",
            ),
        ]

    def __str__(self):
        return f"appointment_resource ({self.appointment_id}, {self.resource_id})"


class AppointmentNotification(models.Model):
    class Kind(models.TextChoices):
        CREATED_CONFIRMED = "created_confirmed"
        CREATED_REQUESTED = "created_requested"
        CONFIRMED = "confirmed"
        DECLINED = "declined"
        RESCHEDULED = "rescheduled"
        CANCELLED = "cancelled"

    class Status(models.TextChoices):
        PENDING = "pending"
        SENDING = "sending"
        SENT = "sent"
        EXHAUSTED = "exhausted"

    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    workspace = models.ForeignKey("workspaces.Workspace", on_delete=models.PROTECT)
    appointment = models.ForeignKey(Appointment, on_delete=models.PROTECT)
    kind = models.CharField(max_length=24, choices=Kind)
    channel = models.CharField(max_length=16, default="email")
    locale = models.CharField(max_length=8)
    status = models.CharField(max_length=16, choices=Status, default=Status.PENDING)
    attempt_count = models.PositiveSmallIntegerField(default=0)
    next_retry_at = models.DateTimeField(null=True)
    last_attempt_at = models.DateTimeField(null=True)
    sent_at = models.DateTimeField(null=True)
    last_error_code = models.CharField(max_length=32, null=True)  # noqa: DJ001
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()

    class Meta:
        indexes = [
            models.Index(
                fields=("workspace", "appointment", "created_at", "id"),
                name="booking_notif_appt_idx",
            ),
            models.Index(
                fields=("status", "next_retry_at", "id"),
                name="booking_notif_due_idx",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(
                    kind__in=(
                        "created_confirmed",
                        "created_requested",
                        "confirmed",
                        "declined",
                        "rescheduled",
                        "cancelled",
                    )
                ),
                name="booking_notif_valid_kind",
            ),
            models.CheckConstraint(
                condition=Q(channel__in=("email",)),
                name="booking_notif_valid_channel",
            ),
            models.CheckConstraint(
                condition=Q(locale__in=("ar", "en")),
                name="booking_notif_valid_locale",
            ),
            models.CheckConstraint(
                condition=Q(status__in=("pending", "sending", "sent", "exhausted")),
                name="booking_notif_valid_status",
            ),
            models.CheckConstraint(
                condition=Q(updated_at__gte=F("created_at")),
                name="booking_notif_updated",
            ),
        ]

    def __str__(self):
        return f"appointment notification ({self.workspace_id}, {self.appointment_id}, {self.kind})"


class Occurrence(models.Model):
    class Status(models.TextChoices):
        SCHEDULED = "scheduled"
        CLOSED = "closed"
        CANCELLED = "cancelled"

    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    workspace = models.ForeignKey(
        "workspaces.Workspace",
        on_delete=models.PROTECT,
        related_name="occurrences",
    )
    service_id = models.UUIDField()
    location_id = models.UUIDField()
    provider_id = models.UUIDField(null=True, blank=True)
    branch_id = models.UUIDField(null=True, blank=True)
    department_id = models.UUIDField(null=True, blank=True)
    title = models.JSONField(default=dict, blank=True)
    code = models.CharField(max_length=32, null=True, blank=True)  # noqa: DJ001
    time_zone = models.CharField(max_length=64)
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    total_capacity = models.PositiveIntegerField()
    reserved_quantity = models.PositiveIntegerField(default=0)
    # Past-due rows through this instant have freed their seats while expiry events are pending.
    capacity_released_through = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=16, choices=Status, default=Status.SCHEDULED)
    is_public = models.BooleanField(default=True)
    version = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()

    class Meta:
        indexes = [
            models.Index(
                fields=("workspace", "starts_at", "id"),
                name="booking_occ_ws_starts_idx",
            ),
            models.Index(
                fields=("workspace", "service_id", "status", "starts_at", "id"),
                name="booking_occ_ws_svc_starts_idx",
            ),
            models.Index(
                fields=("workspace", "location_id", "starts_at", "id"),
                name="booking_occ_ws_loc_starts_idx",
            ),
            models.Index(
                fields=("workspace", "branch_id", "department_id"),
                name="booking_occ_ws_scope_idx",
            ),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=("workspace", "code"),
                condition=Q(code__isnull=False),
                name="booking_occ_unique_ws_code",
            ),
            models.CheckConstraint(
                condition=Q(status__in=("scheduled", "closed", "cancelled")),
                name="booking_occ_valid_status",
            ),
            models.CheckConstraint(
                condition=Q(ends_at__gt=F("starts_at")),
                name="booking_occ_time_bounds",
            ),
            models.CheckConstraint(
                condition=Q(
                    total_capacity__gte=1,
                    total_capacity__lte=100000,
                    reserved_quantity__gte=0,
                    reserved_quantity__lte=F("total_capacity"),
                ),
                name="booking_occ_capacity_bounds",
            ),
            models.CheckConstraint(
                condition=Q(department_id__isnull=True) | Q(branch_id__isnull=False),
                name="booking_occ_scope_hierarchy",
            ),
            models.CheckConstraint(
                condition=Q(version__gte=1),
                name="booking_occ_positive_version",
            ),
            models.CheckConstraint(
                condition=Q(updated_at__gte=F("created_at")),
                name="booking_occ_valid_timestamps",
            ),
        ]

    def __str__(self):
        return f"occurrence ({self.workspace_id}, {self.pk})"


class CapacityBooking(models.Model):
    class Status(models.TextChoices):
        HELD = "held"
        CONFIRMED = "confirmed"
        EXPIRED = "expired"
        CANCELLED = "cancelled"

    class Source(models.TextChoices):
        DASHBOARD = "dashboard"
        API = "api"
        PUBLIC = "public"

    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    workspace = models.ForeignKey(
        "workspaces.Workspace",
        on_delete=models.PROTECT,
        related_name="capacity_bookings",
    )
    occurrence = models.ForeignKey(
        Occurrence,
        on_delete=models.PROTECT,
        related_name="capacity_bookings",
    )
    customer_id = models.UUIDField()
    quantity = models.PositiveIntegerField()
    status = models.CharField(max_length=16, choices=Status, default=Status.HELD)
    source = models.CharField(max_length=16, choices=Source)
    hold_expires_at = models.DateTimeField(null=True, blank=True)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    expired_at = models.DateTimeField(null=True, blank=True)
    version = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()

    class Meta:
        indexes = [
            models.Index(
                fields=("workspace", "created_at", "id"),
                name="booking_cap_ws_cursor_idx",
            ),
            models.Index(
                fields=("workspace", "occurrence", "status", "created_at", "id"),
                name="booking_cap_ws_occ_idx",
            ),
            models.Index(
                fields=("workspace", "customer_id", "created_at", "id"),
                name="booking_cap_ws_cust_idx",
            ),
            models.Index(
                fields=("status", "hold_expires_at", "id"),
                condition=Q(status="held"),
                name="booking_cap_due_expiry_idx",
            ),
            models.Index(
                fields=("workspace", "occurrence", "hold_expires_at", "id"),
                condition=Q(status="held"),
                name="booking_cap_occ_expiry_idx",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(status__in=("held", "confirmed", "expired", "cancelled")),
                name="booking_cap_valid_status",
            ),
            models.CheckConstraint(
                condition=Q(source__in=("dashboard", "api", "public")),
                name="booking_cap_valid_source",
            ),
            models.CheckConstraint(
                condition=Q(quantity__gte=1, quantity__lte=100000),
                name="booking_cap_positive_quantity",
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        status="held",
                        hold_expires_at__isnull=False,
                        hold_expires_at__gt=F("created_at"),
                        confirmed_at__isnull=True,
                        cancelled_at__isnull=True,
                        expired_at__isnull=True,
                    )
                    | Q(
                        status="confirmed",
                        confirmed_at__isnull=False,
                        cancelled_at__isnull=True,
                        expired_at__isnull=True,
                    )
                    | Q(
                        status="cancelled",
                        cancelled_at__isnull=False,
                        expired_at__isnull=True,
                    )
                    | Q(
                        status="expired",
                        expired_at__isnull=False,
                        confirmed_at__isnull=True,
                        cancelled_at__isnull=True,
                    )
                ),
                name="booking_cap_status_shape",
            ),
            models.CheckConstraint(
                condition=Q(version__gte=1),
                name="booking_cap_positive_version",
            ),
            models.CheckConstraint(
                condition=Q(updated_at__gte=F("created_at")),
                name="booking_cap_valid_timestamps",
            ),
        ]

    def __str__(self):
        return f"capacity_booking ({self.workspace_id}, {self.pk})"


class FreeBusyGrant(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        ACTIVE = "active", "Active"
        REVOKED = "revoked", "Revoked"

    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    source_workspace = models.ForeignKey(
        "workspaces.Workspace",
        on_delete=models.PROTECT,
        related_name="outgoing_free_busy_grants",
    )
    target_workspace = models.ForeignKey(
        "workspaces.Workspace",
        on_delete=models.PROTECT,
        related_name="incoming_free_busy_grants",
    )
    provider_id = models.UUIDField(null=True, blank=True)
    resource_id = models.UUIDField(null=True, blank=True)
    status = models.CharField(max_length=16, choices=Status, default=Status.PENDING)
    expires_at = models.DateTimeField(null=True, blank=True)
    version = models.PositiveIntegerField(default=1)
    accepted_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    revoked_by_workspace_id = models.UUIDField(null=True, blank=True)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()

    class Meta:
        indexes = [
            models.Index(
                fields=("source_workspace", "created_at", "id"),
                name="booking_fbg_src_cur_idx",
            ),
            models.Index(
                fields=("target_workspace", "created_at", "id"),
                name="booking_fbg_tgt_cur_idx",
            ),
            models.Index(
                fields=("target_workspace", "status", "id"),
                name="booking_fbg_tgt_status_idx",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=~Q(source_workspace=F("target_workspace")),
                name="booking_fbg_distinct_ws",
            ),
            models.CheckConstraint(
                condition=(
                    Q(provider_id__isnull=False, resource_id__isnull=True)
                    | Q(provider_id__isnull=True, resource_id__isnull=False)
                ),
                name="booking_fbg_subject_xor",
            ),
            models.CheckConstraint(
                condition=Q(status__in=("pending", "active", "revoked")),
                name="booking_fbg_valid_status",
            ),
            models.CheckConstraint(
                condition=Q(version__gte=1),
                name="booking_fbg_pos_version",
            ),
            models.CheckConstraint(
                condition=Q(updated_at__gte=F("created_at")),
                name="booking_fbg_valid_ts",
            ),
            models.UniqueConstraint(
                fields=("source_workspace", "target_workspace", "provider_id"),
                condition=Q(provider_id__isnull=False, status__in=("pending", "active")),
                name="booking_fbg_uniq_open_prov",
            ),
            models.UniqueConstraint(
                fields=("source_workspace", "target_workspace", "resource_id"),
                condition=Q(resource_id__isnull=False, status__in=("pending", "active")),
                name="booking_fbg_uniq_open_res",
            ),
        ]

    def __str__(self):
        return (
            f"free_busy_grant ({self.source_workspace_id}->{self.target_workspace_id}, {self.pk})"
        )


class AppointmentWaitlistEntry(models.Model):
    """A workspace-scoped request for an appointment opening."""

    class Status(models.TextChoices):
        WAITING = "waiting"
        PROMOTED = "promoted"
        CANCELLED = "cancelled"
        EXPIRED = "expired"

    class Priority(models.TextChoices):
        NORMAL = "normal"
        URGENT = "urgent"

    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    workspace = models.ForeignKey(
        "workspaces.Workspace",
        on_delete=models.PROTECT,
        related_name="appointment_waitlist_entries",
    )
    customer_id = models.UUIDField()
    service_id = models.UUIDField()
    location_id = models.UUIDField()
    provider_id = models.UUIDField(null=True, blank=True)
    branch_id = models.UUIDField(null=True, blank=True)
    department_id = models.UUIDField(null=True, blank=True)
    preferred_start = models.DateTimeField()
    preferred_end = models.DateTimeField()
    priority = models.CharField(max_length=16, choices=Priority.choices, default=Priority.NORMAL)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.WAITING)
    promoted_appointment_id = models.UUIDField(null=True, blank=True)
    version = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(status__in=("waiting", "promoted", "cancelled", "expired")),
                name="booking_wl_valid_status",
            ),
            models.CheckConstraint(
                condition=Q(priority__in=("normal", "urgent")), name="booking_wl_valid_priority"
            ),
            models.CheckConstraint(
                condition=Q(preferred_end__gt=F("preferred_start")), name="booking_wl_valid_window"
            ),
            models.CheckConstraint(condition=Q(version__gte=1), name="booking_wl_pos_version"),
            models.CheckConstraint(
                condition=Q(updated_at__gte=F("created_at")), name="booking_wl_valid_ts"
            ),
            models.CheckConstraint(
                condition=~Q(status="promoted") | Q(promoted_appointment_id__isnull=False),
                name="booking_wl_promoted_has_appt",
            ),
        ]
        indexes = [
            models.Index(fields=("workspace", "created_at", "id"), name="booking_wl_ws_cur_idx"),
            models.Index(
                fields=("workspace", "status", "location_id", "created_at", "id"),
                name="booking_wl_ws_loc_idx",
            ),
            models.Index(
                fields=("workspace", "branch_id", "department_id", "status"),
                name="booking_wl_ws_scope_idx",
            ),
        ]

    def __str__(self):
        return f"appointment waitlist entry ({self.workspace_id}, {self.pk})"
