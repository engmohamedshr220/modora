import uuid

from django.db import models
from django.utils import timezone


class Workspace(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey("identity.PlatformAccount", on_delete=models.PROTECT)
    name = models.CharField(max_length=120)
    default_locale = models.CharField(max_length=2)
    currency = models.CharField(max_length=3)
    time_zone = models.CharField(max_length=64)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["owner"], name="workspace_unique_owner"),
            models.CheckConstraint(
                condition=models.Q(default_locale__in=["ar", "en"]), name="workspace_valid_locale"
            ),
        ]

    def __str__(self):
        return str(self.pk)


class Membership(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(Workspace, on_delete=models.PROTECT)
    user = models.ForeignKey("identity.PlatformAccount", on_delete=models.PROTECT)
    role = models.CharField(max_length=32)
    status = models.CharField(max_length=32)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["workspace", "user"], name="membership_unique_user"),
            models.UniqueConstraint(
                fields=["workspace"],
                condition=models.Q(role="owner"),
                name="membership_unique_owner",
            ),
        ]

    def __str__(self):
        return str(self.pk)


class ProvisioningReceipt(models.Model):
    account = models.OneToOneField("identity.PlatformAccount", on_delete=models.PROTECT)
    workspace = models.OneToOneField(Workspace, on_delete=models.PROTECT)
    key_digest = models.CharField(max_length=64)
    fingerprint = models.CharField(max_length=64)
    response_body = models.JSONField()
    created_at = models.DateTimeField(default=timezone.now)

    def __str__(self):
        return str(self.pk)


class WorkspaceEntitlement(models.Model):
    workspace = models.ForeignKey(Workspace, on_delete=models.PROTECT)
    module_code = models.CharField(max_length=32)
    is_enabled = models.BooleanField(default=False)
    unit_limit = models.PositiveIntegerField(null=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "module_code"], name="workspace_entitlement_unique_module"
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(
                        module_code__in=("professional_profile", "appointment_booking"),
                        unit_limit__isnull=True,
                    )
                    | models.Q(
                        module_code="service_catalog",
                        unit_limit__isnull=False,
                        unit_limit__gte=0,
                        unit_limit__lte=2147483647,
                    )
                ),
                name="workspace_entitlement_valid_module_limit",
            ),
        ]

    def __str__(self):
        return f"{self.workspace_id}:{self.module_code}"


class WorkspaceAuditEntry(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(
        Workspace, on_delete=models.PROTECT, related_name="+", db_index=False
    )
    action = models.CharField(max_length=32)
    actor_membership_id = models.UUIDField()
    occurred_at = models.DateTimeField()
    request_id = models.UUIDField(null=True)
    changed_fields = models.JSONField()

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(
                    action__in=[
                        "workspace.created",
                        "workspace.settings_updated",
                        "workspace.support_inspected",
                    ]
                ),
                name="workspace_audit_valid_action",
            ),
            models.UniqueConstraint(
                fields=["workspace"],
                condition=models.Q(action="workspace.created"),
                name="workspace_audit_one_creation",
            ),
        ]
        indexes = [
            models.Index(
                fields=["workspace", "-occurred_at", "-id"], name="ws_audit_scope_time_idx"
            )
        ]

    def __str__(self):
        return str(self.pk)


class WorkspaceOnboarding(models.Model):
    STATUS_CHOICES = [
        ("in_progress", "in_progress"),
        ("confirmed", "confirmed"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.OneToOneField(Workspace, on_delete=models.PROTECT, related_name="onboarding")
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default="in_progress")
    current_step = models.CharField(max_length=40, default="profile")
    selected_modules = models.JSONField(default=list)
    draft_payload = models.JSONField(default=dict)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    version = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(status__in=["in_progress", "confirmed"]),
                name="workspace_onboarding_valid_status",
            ),
            models.CheckConstraint(
                condition=models.Q(version__gte=1),
                name="workspace_onboarding_positive_version",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(status="in_progress", confirmed_at__isnull=True)
                    | models.Q(status="confirmed", confirmed_at__isnull=False)
                ),
                name="workspace_onboarding_confirmed_at_matches_status",
            ),
            models.CheckConstraint(
                condition=models.Q(updated_at__gte=models.F("created_at")),
                name="workspace_onboarding_valid_timestamps",
            ),
        ]

    def __str__(self):
        return f"onboarding:{self.status} ({self.workspace_id})"


class WaitlistEntry(models.Model):
    fingerprint = models.CharField(max_length=64, unique=True)
    email = models.EmailField(max_length=254)
    locale = models.CharField(max_length=2, default="en")
    offering_slug = models.CharField(max_length=64)
    consent_given_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "workspaces_waitlist_entry"

    def __str__(self):
        return f"{self.offering_slug}:{self.fingerprint[:8]}"
