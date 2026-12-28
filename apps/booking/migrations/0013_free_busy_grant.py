import uuid

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("booking", "0012_capacity_booking"),
    ]

    operations = [
        migrations.CreateModel(
            name="FreeBusyGrant",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4, editable=False, primary_key=True, serialize=False
                    ),
                ),
                ("provider_id", models.UUIDField(blank=True, null=True)),
                ("resource_id", models.UUIDField(blank=True, null=True)),
                (
                    "status",
                    models.CharField(
                        choices=[
                            ("pending", "Pending"),
                            ("active", "Active"),
                            ("revoked", "Revoked"),
                        ],
                        default="pending",
                        max_length=16,
                    ),
                ),
                ("expires_at", models.DateTimeField(blank=True, null=True)),
                ("version", models.PositiveIntegerField(default=1)),
                ("accepted_at", models.DateTimeField(blank=True, null=True)),
                ("revoked_at", models.DateTimeField(blank=True, null=True)),
                ("revoked_by_workspace_id", models.UUIDField(blank=True, null=True)),
                ("created_at", models.DateTimeField()),
                ("updated_at", models.DateTimeField()),
                (
                    "source_workspace",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="outgoing_free_busy_grants",
                        to="workspaces.workspace",
                    ),
                ),
                (
                    "target_workspace",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="incoming_free_busy_grants",
                        to="workspaces.workspace",
                    ),
                ),
            ],
            options={
                "indexes": [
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
                ],
                "constraints": [
                    models.CheckConstraint(
                        condition=models.Q(
                            ("source_workspace", models.F("target_workspace")), _negated=True
                        ),
                        name="booking_fbg_distinct_ws",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(
                            models.Q(("provider_id__isnull", False), ("resource_id__isnull", True)),
                            models.Q(("provider_id__isnull", True), ("resource_id__isnull", False)),
                            _connector="OR",
                        ),
                        name="booking_fbg_subject_xor",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(("status__in", ("pending", "active", "revoked"))),
                        name="booking_fbg_valid_status",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(("version__gte", 1)),
                        name="booking_fbg_pos_version",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(("updated_at__gte", models.F("created_at"))),
                        name="booking_fbg_valid_ts",
                    ),
                    models.UniqueConstraint(
                        condition=models.Q(
                            ("provider_id__isnull", False), ("status__in", ("pending", "active"))
                        ),
                        fields=("source_workspace", "target_workspace", "provider_id"),
                        name="booking_fbg_uniq_open_prov",
                    ),
                    models.UniqueConstraint(
                        condition=models.Q(
                            ("resource_id__isnull", False), ("status__in", ("pending", "active"))
                        ),
                        fields=("source_workspace", "target_workspace", "resource_id"),
                        name="booking_fbg_uniq_open_res",
                    ),
                ],
            },
        ),
    ]
