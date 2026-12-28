import uuid

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("booking", "0009_appointment_provider_occupancy_index"),
        ("workspaces", "0009_resource_management_entitlement_and_audit"),
    ]

    operations = [
        migrations.AddIndex(
            model_name="appointment",
            index=models.Index(
                fields=("workspace", "occupied_start", "id"),
                name="booking_appt_ws_occ_idx",
            ),
        ),
        migrations.CreateModel(
            name="AppointmentResource",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4, editable=False, primary_key=True, serialize=False
                    ),
                ),
                ("resource_id", models.UUIDField()),
                (
                    "appointment",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="resource_links",
                        to="booking.appointment",
                    ),
                ),
                (
                    "workspace",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        to="workspaces.workspace",
                    ),
                ),
            ],
            options={
                "indexes": [
                    models.Index(
                        fields=("workspace", "resource_id", "appointment"),
                        name="booking_appt_res_ws_res_idx",
                    ),
                ],
                "constraints": [
                    models.UniqueConstraint(
                        fields=("appointment", "resource_id"),
                        name="booking_appt_res_unique",
                    ),
                ],
            },
        ),
    ]
