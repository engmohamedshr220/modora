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
