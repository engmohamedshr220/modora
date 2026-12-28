import uuid

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("catalog", "0009_bookable_resource"),
    ]

    operations = [
        migrations.CreateModel(
            name="DepartmentProviderAssignment",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4, editable=False, primary_key=True, serialize=False
                    ),
                ),
                ("branch_id", models.UUIDField()),
                ("department_id", models.UUIDField()),
                ("is_primary", models.BooleanField(default=False)),
                ("version", models.PositiveIntegerField(default=1)),
                ("created_at", models.DateTimeField()),
                ("updated_at", models.DateTimeField()),
                (
                    "provider",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="department_assignments",
                        to="catalog.provider",
                    ),
                ),
                (
                    "workspace",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="department_provider_assignments",
                        to="workspaces.workspace",
                    ),
                ),
            ],
            options={
                "indexes": [
                    models.Index(
                        fields=["workspace", "created_at", "id"],
                        name="catalog_dept_prov_ws_cur_idx",
                    ),
                    models.Index(
                        fields=["workspace", "department_id", "created_at", "id"],
                        name="catalog_dept_prov_dept_idx",
                    ),
                    models.Index(
                        fields=["workspace", "branch_id", "created_at", "id"],
                        name="catalog_dept_prov_branch_idx",
                    ),
                    models.Index(
                        fields=["workspace", "provider", "created_at", "id"],
                        name="catalog_dept_prov_prov_idx",
                    ),
                ],
                "constraints": [
                    models.UniqueConstraint(
                        fields=("workspace", "provider", "department_id"),
                        name="catalog_dept_prov_unique",
                    ),
                    models.UniqueConstraint(
                        condition=models.Q(("is_primary", True)),
                        fields=("workspace", "provider"),
                        name="catalog_dept_prov_one_primary",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(("version__gte", 1)),
                        name="catalog_dept_prov_pos_version",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(("updated_at__gte", models.F("created_at"))),
                        name="catalog_dept_prov_valid_ts",
                    ),
                ],
            },
        ),
    ]
