import uuid

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("catalog", "0008_provider_linked_account"),
        ("workspaces", "0009_resource_management_entitlement_and_audit"),
    ]

    operations = [
        migrations.CreateModel(
            name="BookableResource",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4, editable=False, primary_key=True, serialize=False
                    ),
                ),
                ("name", models.JSONField()),
                ("code", models.CharField(max_length=32)),
                (
                    "resource_type",
                    models.CharField(
                        choices=[
                            ("room", "room"),
                            ("court", "court"),
                            ("equipment", "equipment"),
                            ("chair", "chair"),
                            ("bay", "bay"),
                            ("table", "table"),
                            ("other", "other"),
                        ],
                        max_length=24,
                    ),
                ),
                ("description", models.JSONField(blank=True, default=dict)),
                (
                    "status",
                    models.CharField(
                        choices=[
                            ("active", "active"),
                            ("inactive", "inactive"),
                            ("archived", "archived"),
                        ],
                        default="active",
                        max_length=16,
                    ),
                ),
                ("branch_id", models.UUIDField(blank=True, null=True)),
                ("department_id", models.UUIDField(blank=True, null=True)),
                ("version", models.PositiveIntegerField(default=1)),
                ("created_at", models.DateTimeField()),
                ("updated_at", models.DateTimeField()),
                (
                    "location",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="bookable_resources",
                        to="catalog.location",
                    ),
                ),
                (
                    "workspace",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="bookable_resources",
                        to="workspaces.workspace",
                    ),
                ),
            ],
            options={
                "indexes": [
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
                ],
                "constraints": [
                    models.UniqueConstraint(
                        fields=("workspace", "location", "code"),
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
                        condition=models.Q(department_id__isnull=True)
                        | models.Q(branch_id__isnull=False),
                        name="catalog_resource_scope_hierarchy",
                    ),
                ],
            },
        ),
    ]
