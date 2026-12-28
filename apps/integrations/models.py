import uuid

from django.db import models


class Event(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey("workspaces.Workspace", on_delete=models.PROTECT)
    type = models.CharField(max_length=100)
    version = models.PositiveIntegerField()
    occurred_at = models.DateTimeField()
    request_id = models.UUIDField(null=True)
    actor_type = models.CharField(max_length=32)
    actor_id = models.UUIDField()
    data = models.JSONField()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["workspace"],
                condition=models.Q(type="workspace.created"),
                name="event_unique_workspace_created",
            ),
            models.CheckConstraint(
                condition=models.Q(version__gt=0), name="event_positive_version"
            ),
        ]

    def __str__(self):
        return str(self.pk)


class ApiCredential(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey("workspaces.Workspace", on_delete=models.PROTECT)
    label = models.CharField(max_length=80)
    scope_mask = models.PositiveBigIntegerField()
    secret_digest = models.CharField(max_length=64, unique=True, editable=False)
    created_at = models.DateTimeField()
    expires_at = models.DateTimeField()
    revoked_at = models.DateTimeField(null=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(scope_mask__gte=1, scope_mask__lte=1099511627775),
                name="api_cred_valid_scopes",
            ),
            models.CheckConstraint(
                condition=models.Q(expires_at__gt=models.F("created_at")),
                name="api_cred_valid_expiry",
            ),
            models.CheckConstraint(
                condition=models.Q(revoked_at__isnull=True)
                | models.Q(
                    revoked_at__gte=models.F("created_at"), revoked_at__lt=models.F("expires_at")
                ),
                name="api_cred_valid_revocation",
            ),
        ]
        indexes = [
            models.Index(
                fields=["workspace", "created_at", "id"], name="api_cred_workspace_order_idx"
            )
        ]

    def __str__(self):
        return str(self.pk)


class CredentialLifecycleEntry(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey("workspaces.Workspace", on_delete=models.PROTECT)
    actor_account_id = models.UUIDField()
    actor_membership_id = models.UUIDField()
    action = models.CharField(max_length=8)
    credential = models.ForeignKey(ApiCredential, on_delete=models.PROTECT, related_name="+")
    previous_credential = models.ForeignKey(
        ApiCredential, on_delete=models.PROTECT, related_name="+", null=True
    )
    occurred_at = models.DateTimeField()
    request_id = models.UUIDField(null=True)
    key_digest = models.CharField(max_length=64, null=True)  # noqa: DJ001
    fingerprint = models.CharField(max_length=64, null=True)  # noqa: DJ001

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(
                        action="issued",
                        previous_credential__isnull=True,
                        key_digest__isnull=False,
                        fingerprint__isnull=False,
                    )
                    | (
                        models.Q(
                            action="rotated",
                            previous_credential__isnull=False,
                            key_digest__isnull=False,
                            fingerprint__isnull=False,
                        )
                        & ~models.Q(previous_credential=models.F("credential"))
                    )
                    | models.Q(
                        action="revoked",
                        previous_credential__isnull=True,
                        key_digest__isnull=True,
                        fingerprint__isnull=True,
                    )
                ),
                name="cred_action_valid_shape",
            ),
            models.UniqueConstraint(
                fields=["workspace", "actor_account_id", "action", "key_digest"],
                condition=models.Q(key_digest__isnull=False),
                name="cred_action_retry_unique",
            ),
            models.UniqueConstraint(
                fields=["previous_credential"],
                condition=models.Q(action="rotated"),
                name="cred_action_one_replacement",
            ),
        ]
        indexes = [
            models.Index(
                fields=["workspace", "occurred_at", "id"], name="cred_action_workspace_time_idx"
            )
        ]

    def __str__(self):
        return str(self.pk)


class IdempotencyRecord(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey("workspaces.Workspace", on_delete=models.PROTECT)
    caller_type = models.CharField(max_length=32)
    caller_id = models.UUIDField()
    operation = models.CharField(max_length=100)
    key_digest = models.CharField(max_length=64)
    fingerprint = models.CharField(max_length=64)
    status = models.CharField(max_length=16)
    response_status = models.PositiveSmallIntegerField(null=True)
    response_body = models.JSONField(null=True)
    created_at = models.DateTimeField()
    completed_at = models.DateTimeField(null=True)
    expires_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "caller_type", "caller_id", "operation", "key_digest"],
                name="idempotency_record_scope_unique",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    caller_type__in=["member", "api_credential", "public_guest", "public_account"]
                ),
                name="idempotency_record_valid_caller",
            ),
            models.CheckConstraint(
                condition=models.Q(status__in=["in_progress", "completed"]),
                name="idempotency_record_valid_status",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(
                        status="in_progress",
                        response_status__isnull=True,
                        response_body__isnull=True,
                        completed_at__isnull=True,
                    )
                    | models.Q(
                        status="completed",
                        response_status__gte=100,
                        response_status__lte=599,
                        response_body__isnull=False,
                        completed_at__isnull=False,
                    )
                ),
                name="idempotency_record_valid_shape",
            ),
            models.CheckConstraint(
                condition=models.Q(expires_at__gt=models.F("created_at")),
                name="idempotency_record_valid_expiry",
            ),
        ]
        indexes = [
            models.Index(
                fields=["expires_at", "id"],
                name="idempotency_record_expiry_idx",
            )
        ]

    def __str__(self):
        return str(self.pk)


class WebhookEndpoint(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey("workspaces.Workspace", on_delete=models.PROTECT)
    label = models.CharField(max_length=80)
    url = models.CharField(max_length=2048)
    event_types = models.JSONField()
    status = models.CharField(max_length=16)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(status__in=["active", "disabled"]),
                name="webhook_endpoint_valid_status",
            ),
        ]
        indexes = [
            models.Index(
                fields=["workspace", "created_at", "id"],
                name="webhook_ep_ws_order_idx",
            )
        ]

    def __str__(self):
        return str(self.pk)


class WebhookSigningSecret(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey("workspaces.Workspace", on_delete=models.PROTECT)
    endpoint = models.ForeignKey(
        WebhookEndpoint, on_delete=models.PROTECT, related_name="signing_secrets"
    )
    actor_account_id = models.UUIDField()
    action = models.CharField(max_length=16)
    prefix = models.CharField(max_length=16)
    encrypted_secret = models.TextField()
    key_digest = models.CharField(max_length=64)
    fingerprint = models.CharField(max_length=64)
    created_at = models.DateTimeField()
    expires_at = models.DateTimeField(null=True)
    revoked_at = models.DateTimeField(null=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(action__in=["created", "rotated"]),
                name="webhook_secret_valid_action",
            ),
            models.UniqueConstraint(
                fields=["endpoint"],
                condition=models.Q(expires_at__isnull=True, revoked_at__isnull=True),
                name="webhook_secret_one_primary",
            ),
            models.UniqueConstraint(
                fields=["workspace", "actor_account_id", "action", "key_digest"],
                name="webhook_secret_retry_unique",
            ),
            models.CheckConstraint(
                condition=models.Q(expires_at__isnull=True)
                | models.Q(expires_at__gt=models.F("created_at")),
                name="webhook_secret_valid_expiry",
            ),
            models.CheckConstraint(
                condition=models.Q(revoked_at__isnull=True)
                | models.Q(revoked_at__gte=models.F("created_at")),
                name="webhook_secret_valid_revocation",
            ),
        ]
        indexes = [
            models.Index(
                fields=["endpoint", "expires_at", "revoked_at"],
                name="webhook_secret_active_idx",
            )
        ]

    def __str__(self):
        return str(self.pk)


class WebhookDelivery(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey("workspaces.Workspace", on_delete=models.PROTECT)
    event = models.ForeignKey(Event, on_delete=models.PROTECT, related_name="deliveries")
    endpoint = models.ForeignKey(
        WebhookEndpoint, on_delete=models.PROTECT, related_name="deliveries"
    )
    status = models.CharField(max_length=16)
    attempt_count = models.PositiveIntegerField(default=0)
    next_retry_at = models.DateTimeField(null=True)
    last_attempt_at = models.DateTimeField(null=True)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["event", "endpoint"],
                name="webhook_delivery_unique_event_endpoint",
            ),
            models.CheckConstraint(
                condition=models.Q(status__in=["pending", "delivering", "succeeded", "exhausted"]),
                name="webhook_delivery_valid_status",
            ),
        ]
        indexes = [
            models.Index(
                fields=["status", "next_retry_at", "id"],
                name="webhook_delivery_due_idx",
            ),
            models.Index(
                fields=["workspace", "created_at", "id"],
                name="wh_deliv_ws_order_idx",
            ),
        ]

    def __str__(self):
        return str(self.pk)


class WebhookDeliveryAttempt(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    delivery = models.ForeignKey(WebhookDelivery, on_delete=models.PROTECT, related_name="attempts")
    attempt_number = models.PositiveIntegerField()
    started_at = models.DateTimeField()
    finished_at = models.DateTimeField()
    response_status = models.PositiveSmallIntegerField(null=True)
    error_code = models.CharField(max_length=32, null=True)  # noqa: DJ001
    duration_ms = models.PositiveIntegerField()
    request_id = models.UUIDField(null=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["delivery", "attempt_number"],
                name="webhook_attempt_unique_number",
            ),
            models.CheckConstraint(
                condition=models.Q(attempt_number__gt=0),
                name="webhook_attempt_positive_number",
            ),
        ]
        indexes = [
            models.Index(
                fields=["delivery", "attempt_number"],
                name="webhook_attempt_delivery_idx",
            )
        ]

    def __str__(self):
        return str(self.pk)
