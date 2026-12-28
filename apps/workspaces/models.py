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


class Branch(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(Workspace, on_delete=models.PROTECT, related_name="branches")
    name = models.JSONField()
    code = models.CharField(max_length=32)
    status = models.CharField(max_length=16, default="active")
    version = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["workspace", "code"], name="ws_branch_unique_code"),
            models.CheckConstraint(
                condition=models.Q(status__in=["active", "archived"]),
                name="ws_branch_valid_status",
            ),
            models.CheckConstraint(
                condition=models.Q(version__gte=1),
                name="ws_branch_positive_version",
            ),
            models.CheckConstraint(
                condition=models.Q(updated_at__gte=models.F("created_at")),
                name="ws_branch_valid_timestamps",
            ),
        ]
        indexes = [
            models.Index(
                fields=["workspace", "created_at", "id"],
                name="ws_branch_ws_order_idx",
            ),
        ]

    def __str__(self):
        return str(self.pk)


class Department(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(Workspace, on_delete=models.PROTECT, related_name="departments")
    branch = models.ForeignKey(Branch, on_delete=models.PROTECT, related_name="departments")
    name = models.JSONField()
    code = models.CharField(max_length=32)
    status = models.CharField(max_length=16, default="active")
    version = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "branch", "code"],
                name="ws_dept_unique_code",
            ),
            models.CheckConstraint(
                condition=models.Q(status__in=["active", "archived"]),
                name="ws_dept_valid_status",
            ),
            models.CheckConstraint(
                condition=models.Q(version__gte=1),
                name="ws_dept_positive_version",
            ),
            models.CheckConstraint(
                condition=models.Q(updated_at__gte=models.F("created_at")),
                name="ws_dept_valid_timestamps",
            ),
        ]
        indexes = [
            models.Index(
                fields=["workspace", "created_at", "id"],
                name="ws_dept_ws_order_idx",
            ),
            models.Index(
                fields=["workspace", "branch", "created_at", "id"],
                name="ws_dept_branch_order_idx",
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
    branch = models.ForeignKey(
        Branch, on_delete=models.PROTECT, null=True, blank=True, related_name="memberships"
    )
    department = models.ForeignKey(
        Department, on_delete=models.PROTECT, null=True, blank=True, related_name="memberships"
    )
    revoked_at = models.DateTimeField(null=True, blank=True)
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
            models.CheckConstraint(
                condition=(
                    (models.Q(department__isnull=True) | models.Q(branch__isnull=False))
                    & (
                        ~models.Q(role="owner")
                        | models.Q(branch__isnull=True, department__isnull=True)
                    )
                ),
                name="ws_membership_scope_hierarchy",
            ),
        ]
        indexes = [
            models.Index(
                fields=["workspace", "created_at", "id"],
                name="ws_membership_ws_order_idx",
            ),
            models.Index(
                fields=["user", "status", "created_at", "id"],
                name="ws_membership_user_active_idx",
            ),
            models.Index(
                fields=["workspace", "branch", "department"],
                name="ws_membership_ws_scope_idx",
            ),
        ]

    def __str__(self):
        return str(self.pk)


class StaffInvitation(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(
        Workspace, on_delete=models.PROTECT, related_name="staff_invitations"
    )
    email = models.EmailField(max_length=254)
    canonical_email = models.CharField(max_length=254)
    role = models.CharField(max_length=32)
    locale = models.CharField(max_length=2)
    status = models.CharField(max_length=16)
    branch = models.ForeignKey(
        Branch, on_delete=models.PROTECT, null=True, blank=True, related_name="staff_invitations"
    )
    department = models.ForeignKey(
        Department,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="staff_invitations",
    )
    token_digest = models.CharField(max_length=64, unique=True, editable=False)
    encrypted_token = models.TextField(blank=True, default="")
    invited_by_actor_type = models.CharField(max_length=32)
    invited_by_actor_id = models.UUIDField()
    accepted_by_user = models.ForeignKey(
        "identity.PlatformAccount",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )
    membership = models.ForeignKey(
        Membership,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="source_invitations",
    )
    expires_at = models.DateTimeField()
    accepted_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    delivery_state = models.CharField(max_length=16, default="pending")
    delivery_attempt_count = models.PositiveSmallIntegerField(default=0)
    next_delivery_at = models.DateTimeField(null=True, blank=True)
    last_delivery_attempt_at = models.DateTimeField(null=True, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    last_delivery_error_code = models.CharField(max_length=64, null=True, blank=True)  # noqa: DJ001
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(role__in=["receptionist", "provider"]),
                name="staff_inv_valid_role",
            ),
            models.CheckConstraint(
                condition=models.Q(locale__in=["ar", "en"]),
                name="staff_inv_valid_locale",
            ),
            models.CheckConstraint(
                condition=models.Q(status__in=["pending", "accepted", "revoked", "expired"]),
                name="staff_inv_valid_status",
            ),
            models.CheckConstraint(
                condition=models.Q(invited_by_actor_type__in=["member", "api_credential"]),
                name="staff_inv_valid_actor_type",
            ),
            models.CheckConstraint(
                condition=models.Q(expires_at__gt=models.F("created_at")),
                name="staff_inv_expiry_after_create",
            ),
            models.CheckConstraint(
                condition=models.Q(updated_at__gte=models.F("created_at")),
                name="staff_inv_updated_order",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(
                        status="pending",
                        accepted_at__isnull=True,
                        revoked_at__isnull=True,
                        accepted_by_user__isnull=True,
                        membership__isnull=True,
                    )
                    | models.Q(
                        status="accepted",
                        accepted_at__isnull=False,
                        revoked_at__isnull=True,
                        accepted_by_user__isnull=False,
                        membership__isnull=False,
                        encrypted_token="",
                    )
                    | models.Q(
                        status="revoked",
                        revoked_at__isnull=False,
                        accepted_at__isnull=True,
                        encrypted_token="",
                    )
                    | models.Q(
                        status="expired",
                        accepted_at__isnull=True,
                        revoked_at__isnull=True,
                        encrypted_token="",
                    )
                ),
                name="staff_inv_status_shape",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    delivery_state__in=["pending", "sending", "sent", "exhausted", "suppressed"]
                ),
                name="staff_inv_delivery_state",
            ),
            models.CheckConstraint(
                condition=models.Q(delivery_attempt_count__lte=5),
                name="staff_inv_attempt_bound",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(
                        delivery_state="pending",
                        next_delivery_at__isnull=False,
                        sent_at__isnull=True,
                    )
                    | models.Q(
                        delivery_state="sending",
                        last_delivery_attempt_at__isnull=False,
                        sent_at__isnull=True,
                    )
                    | models.Q(
                        delivery_state="sent",
                        sent_at__isnull=False,
                        next_delivery_at__isnull=True,
                        encrypted_token="",
                    )
                    | models.Q(
                        delivery_state="exhausted",
                        next_delivery_at__isnull=True,
                        sent_at__isnull=True,
                        encrypted_token="",
                    )
                    | models.Q(
                        delivery_state="suppressed",
                        next_delivery_at__isnull=True,
                        sent_at__isnull=True,
                        encrypted_token="",
                    )
                ),
                name="staff_inv_delivery_shape",
            ),
            models.UniqueConstraint(
                fields=["workspace", "canonical_email"],
                condition=models.Q(status="pending"),
                name="staff_inv_unique_pending_email",
            ),
            models.CheckConstraint(
                condition=models.Q(department__isnull=True) | models.Q(branch__isnull=False),
                name="staff_inv_scope_hierarchy",
            ),
        ]
        indexes = [
            models.Index(
                fields=["workspace", "created_at", "id"],
                name="ws_staff_inv_ws_order_idx",
            ),
            models.Index(
                fields=["delivery_state", "next_delivery_at", "id"],
                name="ws_staff_inv_due_idx",
            ),
            models.Index(
                fields=["delivery_state", "last_delivery_attempt_at", "id"],
                name="ws_staff_inv_stale_idx",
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
                        module_code__in=(
                            "professional_profile",
                            "appointment_booking",
                            "resource_management",
                            "capacity_booking",
                            "crm",
                            "billing",
                            "payments",
                            "orders",
                            "legal",
                        ),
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
                        "membership.invited",
                        "membership.invitation_revoked",
                        "membership.accepted",
                        "membership.revoked",
                        "membership.scope_updated",
                        "branch.created",
                        "branch.updated",
                        "branch.archived",
                        "department.created",
                        "department.updated",
                        "department.archived",
                        "resource.created",
                        "resource.updated",
                        "resource.activated",
                        "resource.deactivated",
                        "resource.archived",
                        "occurrence.created",
                        "occurrence.updated",
                        "occurrence.capacity_changed",
                        "occurrence.closed",
                        "occurrence.reopened",
                        "occurrence.cancelled",
                        "capacity_booking.held",
                        "capacity_booking.confirmed",
                        "capacity_booking.cancelled",
                        "capacity_booking.expired",
                        "lead.created",
                        "lead.updated",
                        "deal.created",
                        "deal.stage_changed",
                        "pipeline.updated",
                        "follow_up.created",
                        "follow_up.updated",
                        "follow_up.completed",
                        "follow_up.cancelled",
                        "billing_record.created",
                        "billing_record.updated",
                        "billing_record.issued",
                        "billing_record.voided",
                        "billing_record.settled",
                        "payment_gateway.configured",
                        "payment.initiated",
                        "payment.succeeded",
                        "payment.failed",
                        "payment.reconciled",
                        "payment.late_flagged",
                        "payment.refunded",
                        "menu.item_created",
                        "menu.item_updated",
                        "menu.item_published",
                        "menu.item_unpublished",
                        "menu.item_archived",
                        "order.submitted",
                        "order.confirmed",
                        "order.preparing",
                        "order.ready",
                        "order.completed",
                        "order.cancelled",
                        "case.created",
                        "case.updated",
                        "case.status_changed",
                        "case.archived",
                        "case_party.added",
                        "case_party.updated",
                        "case_party.removed",
                        "case_document.uploaded",
                        "case_document.updated",
                        "case_document.archived",
                        "case_document.access_granted",
                        "case_document.access_revoked",
                        "case_task.created",
                        "case_task.updated",
                        "case_task.completed",
                        "case_task.cancelled",
                        "assignment.changed",
                        "free_busy_grant.created",
                        "free_busy_grant.accepted",
                        "free_busy_grant.revoked",
                        "appointment.transferred",
                        "waitlist.updated",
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
