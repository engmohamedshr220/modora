import uuid

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("integrations", "0004_webhook_endpoints"),
        ("workspaces", "0003_workspaceauditentry"),
    ]

    operations = [
        migrations.CreateModel(
            name="WebhookDelivery",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4, editable=False, primary_key=True, serialize=False
                    ),
                ),
                ("status", models.CharField(max_length=16)),
                ("attempt_count", models.PositiveIntegerField(default=0)),
                ("next_retry_at", models.DateTimeField(null=True)),
                ("last_attempt_at", models.DateTimeField(null=True)),
                ("created_at", models.DateTimeField()),
                ("updated_at", models.DateTimeField()),
                (
                    "endpoint",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="deliveries",
                        to="integrations.webhookendpoint",
                    ),
                ),
                (
                    "event",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="deliveries",
                        to="integrations.event",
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
                        fields=["status", "next_retry_at", "id"],
                        name="webhook_delivery_due_idx",
                    ),
                    models.Index(
                        fields=["workspace", "created_at", "id"],
                        name="wh_deliv_ws_order_idx",
                    ),
                ],
                "constraints": [
                    models.UniqueConstraint(
                        fields=("event", "endpoint"),
                        name="webhook_delivery_unique_event_endpoint",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(
                            ("status__in", ["pending", "delivering", "succeeded", "exhausted"])
                        ),
                        name="webhook_delivery_valid_status",
                    ),
                ],
            },
        ),
        migrations.CreateModel(
            name="WebhookDeliveryAttempt",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4, editable=False, primary_key=True, serialize=False
                    ),
                ),
                ("attempt_number", models.PositiveIntegerField()),
                ("started_at", models.DateTimeField()),
                ("finished_at", models.DateTimeField()),
                ("response_status", models.PositiveSmallIntegerField(null=True)),
                ("error_code", models.CharField(max_length=32, null=True)),
                ("duration_ms", models.PositiveIntegerField()),
                ("request_id", models.UUIDField(null=True)),
                (
                    "delivery",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="attempts",
                        to="integrations.webhookdelivery",
                    ),
                ),
            ],
            options={
                "indexes": [
                    models.Index(
                        fields=["delivery", "attempt_number"],
                        name="webhook_attempt_delivery_idx",
                    )
                ],
                "constraints": [
                    models.UniqueConstraint(
                        fields=("delivery", "attempt_number"),
                        name="webhook_attempt_unique_number",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(("attempt_number__gt", 0)),
                        name="webhook_attempt_positive_number",
                    ),
                ],
            },
        ),
    ]
