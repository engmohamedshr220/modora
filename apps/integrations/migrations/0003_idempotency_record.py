import uuid

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("integrations", "0002_workspace_credentials"),
        ("workspaces", "0003_workspaceauditentry"),
    ]

    operations = [
        migrations.CreateModel(
            name="IdempotencyRecord",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4, editable=False, primary_key=True, serialize=False
                    ),
                ),
                ("caller_type", models.CharField(max_length=32)),
                ("caller_id", models.UUIDField()),
                ("operation", models.CharField(max_length=100)),
                ("key_digest", models.CharField(max_length=64)),
                ("fingerprint", models.CharField(max_length=64)),
                ("status", models.CharField(max_length=16)),
                ("response_status", models.PositiveSmallIntegerField(null=True)),
                ("response_body", models.JSONField(null=True)),
                ("created_at", models.DateTimeField()),
                ("completed_at", models.DateTimeField(null=True)),
                ("expires_at", models.DateTimeField()),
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
                        fields=["expires_at", "id"],
                        name="idempotency_record_expiry_idx",
                    )
                ],
                "constraints": [
                    models.UniqueConstraint(
                        fields=("workspace", "caller_type", "caller_id", "operation", "key_digest"),
                        name="idempotency_record_scope_unique",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(("caller_type__in", ["member", "api_credential"])),
                        name="idempotency_record_valid_caller",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(("status__in", ["in_progress", "completed"])),
                        name="idempotency_record_valid_status",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(
                            ("completed_at__isnull", True),
                            ("response_body__isnull", True),
                            ("response_status__isnull", True),
                            ("status", "in_progress"),
                        )
                        | models.Q(
                            ("completed_at__isnull", False),
                            ("response_body__isnull", False),
                            ("response_status__gte", 100),
                            ("response_status__lte", 599),
                            ("status", "completed"),
                        ),
                        name="idempotency_record_valid_shape",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(("expires_at__gt", models.F("created_at"))),
                        name="idempotency_record_valid_expiry",
                    ),
                ],
            },
        ),
    ]
