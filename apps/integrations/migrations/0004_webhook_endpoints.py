import uuid

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("integrations", "0003_idempotency_record"),
        ("workspaces", "0003_workspaceauditentry"),
    ]

    operations = [
        migrations.CreateModel(
            name="WebhookEndpoint",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4, editable=False, primary_key=True, serialize=False
                    ),
                ),
                ("label", models.CharField(max_length=80)),
                ("url", models.CharField(max_length=2048)),
                ("event_types", models.JSONField()),
                ("status", models.CharField(max_length=16)),
                ("created_at", models.DateTimeField()),
                ("updated_at", models.DateTimeField()),
                (
                    "workspace",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT, to="workspaces.workspace"
                    ),
                ),
            ],
            options={
                "indexes": [
                    models.Index(
                        fields=["workspace", "created_at", "id"],
                        name="webhook_ep_ws_order_idx",
                    )
                ],
                "constraints": [
                    models.CheckConstraint(
                        condition=models.Q(("status__in", ["active", "disabled"])),
                        name="webhook_endpoint_valid_status",
                    ),
                ],
            },
        ),
        migrations.CreateModel(
            name="WebhookSigningSecret",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4, editable=False, primary_key=True, serialize=False
                    ),
                ),
                ("actor_account_id", models.UUIDField()),
                ("action", models.CharField(max_length=16)),
                ("prefix", models.CharField(max_length=16)),
                ("encrypted_secret", models.TextField()),
                ("key_digest", models.CharField(max_length=64)),
                ("fingerprint", models.CharField(max_length=64)),
                ("created_at", models.DateTimeField()),
                ("expires_at", models.DateTimeField(null=True)),
                ("revoked_at", models.DateTimeField(null=True)),
                (
                    "endpoint",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="signing_secrets",
                        to="integrations.webhookendpoint",
                    ),
                ),
                (
                    "workspace",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT, to="workspaces.workspace"
                    ),
                ),
            ],
            options={
                "indexes": [
                    models.Index(
                        fields=["endpoint", "expires_at", "revoked_at"],
                        name="webhook_secret_active_idx",
                    )
                ],
                "constraints": [
                    models.CheckConstraint(
                        condition=models.Q(("action__in", ["created", "rotated"])),
                        name="webhook_secret_valid_action",
                    ),
                    models.UniqueConstraint(
                        condition=models.Q(
                            ("expires_at__isnull", True), ("revoked_at__isnull", True)
                        ),
                        fields=("endpoint",),
                        name="webhook_secret_one_primary",
                    ),
                    models.UniqueConstraint(
                        fields=("workspace", "actor_account_id", "action", "key_digest"),
                        name="webhook_secret_retry_unique",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(("expires_at__isnull", True))
                        | models.Q(("expires_at__gt", models.F("created_at"))),
                        name="webhook_secret_valid_expiry",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(("revoked_at__isnull", True))
                        | models.Q(("revoked_at__gte", models.F("created_at"))),
                        name="webhook_secret_valid_revocation",
                    ),
                ],
            },
        ),
    ]
