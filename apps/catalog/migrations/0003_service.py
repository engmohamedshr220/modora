import uuid

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("catalog", "0002_location"),
        ("workspaces", "0001_initial"),
    ]

    operations = [
        migrations.CreateModel(
            name="Service",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4, editable=False, primary_key=True, serialize=False
                    ),
                ),
                ("name", models.JSONField()),
                ("description", models.JSONField(blank=True, default=dict)),
                (
                    "booking_model",
                    models.CharField(
                        choices=[("appointment", "appointment"), ("capacity", "capacity")],
                        default="appointment",
                        max_length=16,
                    ),
                ),
                ("duration_minutes", models.PositiveIntegerField()),
                (
                    "price_amount",
                    models.DecimalField(blank=True, decimal_places=2, max_digits=12, null=True),
                ),
                ("currency", models.CharField(max_length=3)),
                ("is_active", models.BooleanField(default=True)),
                ("is_public", models.BooleanField(default=True)),
                ("version", models.PositiveIntegerField(default=1)),
                ("created_at", models.DateTimeField()),
                ("updated_at", models.DateTimeField()),
                (
                    "workspace",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="services",
                        to="workspaces.workspace",
                    ),
                ),
            ],
            options={
                "indexes": [
                    models.Index(
                        fields=["workspace", "created_at", "id"],
                        name="catalog_svc_ws_cursor_idx",
                    ),
                ],
                "constraints": [
                    models.CheckConstraint(
                        condition=models.Q(("booking_model__in", ["appointment", "capacity"])),
                        name="catalog_service_valid_booking_model",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(
                            ("duration_minutes__gte", 5), ("duration_minutes__lte", 1440)
                        ),
                        name="catalog_service_valid_duration",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(("price_amount__isnull", True))
                        | models.Q(("price_amount__gte", 0)),
                        name="catalog_service_non_negative_price",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(("version__gte", 1)),
                        name="catalog_service_positive_version",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(("updated_at__gte", models.F("created_at"))),
                        name="catalog_service_valid_timestamps",
                    ),
                ],
            },
        ),
    ]
