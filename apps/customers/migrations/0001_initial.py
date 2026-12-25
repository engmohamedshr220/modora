import uuid

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True

    dependencies = [
        ("workspaces", "0001_initial"),
    ]

    operations = [
        migrations.CreateModel(
            name="CustomerIdentityPolicy",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4, editable=False, primary_key=True, serialize=False
                    ),
                ),
                (
                    "mode",
                    models.CharField(
                        choices=[
                            ("reuse_existing", "reuse_existing"),
                            ("allow_distinct", "allow_distinct"),
                        ],
                        default="reuse_existing",
                        max_length=24,
                    ),
                ),
                ("match_fields", models.JSONField(default=list)),
                ("allow_guest_booking", models.BooleanField(default=False)),
                ("version", models.PositiveIntegerField(default=1)),
                ("created_at", models.DateTimeField()),
                ("updated_at", models.DateTimeField()),
                (
                    "workspace",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="customer_identity_policy",
                        to="workspaces.workspace",
                    ),
                ),
            ],
            options={
                "constraints": [
                    models.CheckConstraint(
                        condition=models.Q(("mode__in", ["reuse_existing", "allow_distinct"])),
                        name="cust_policy_valid_mode",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(("version__gte", 1)),
                        name="cust_policy_positive_version",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(("updated_at__gte", models.F("created_at"))),
                        name="cust_policy_valid_timestamps",
                    ),
                ],
            },
        ),
        migrations.CreateModel(
            name="Customer",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4, editable=False, primary_key=True, serialize=False
                    ),
                ),
                ("full_name", models.CharField(max_length=160)),
                ("email", models.CharField(blank=True, max_length=254, null=True)),
                (
                    "normalized_email",
                    models.CharField(blank=True, db_index=True, max_length=254, null=True),
                ),
                ("phone", models.CharField(blank=True, max_length=32, null=True)),
                (
                    "normalized_phone",
                    models.CharField(blank=True, db_index=True, max_length=32, null=True),
                ),
                (
                    "preferred_locale",
                    models.CharField(
                        blank=True,
                        choices=[("ar", "ar"), ("en", "en")],
                        max_length=8,
                        null=True,
                    ),
                ),
                ("notes", models.TextField(blank=True, default="", max_length=2000)),
                ("is_active", models.BooleanField(default=True)),
                ("version", models.PositiveIntegerField(default=1)),
                ("created_at", models.DateTimeField()),
                ("updated_at", models.DateTimeField()),
                (
                    "workspace",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="customers",
                        to="workspaces.workspace",
                    ),
                ),
            ],
            options={
                "indexes": [
                    models.Index(
                        fields=["workspace", "created_at", "id"],
                        name="cust_ws_cursor_idx",
                    ),
                ],
                "constraints": [
                    models.CheckConstraint(
                        condition=models.Q(("preferred_locale__isnull", True))
                        | models.Q(("preferred_locale__in", ["ar", "en"])),
                        name="cust_valid_locale",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(("version__gte", 1)),
                        name="cust_positive_version",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(("updated_at__gte", models.F("created_at"))),
                        name="cust_valid_timestamps",
                    ),
                ],
            },
        ),
    ]
