import django.db.models.deletion
from django.db import migrations, models


def snapshot_existing_location_zones(apps, schema_editor):
    appointment = apps.get_model("booking", "Appointment")
    location = apps.get_model("catalog", "Location")
    alias = schema_editor.connection.alias
    zone = (
        location.objects.using(alias)
        .filter(pk=models.OuterRef("location_id"))
        .values("time_zone")[:1]
    )
    appointment.objects.using(alias).update(time_zone=models.Subquery(zone))


class Migration(migrations.Migration):
    dependencies = [
        ("booking", "0003_appointment_occupied_span"),
        ("customers", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="appointment",
            name="customer",
            field=models.ForeignKey(
                null=True, on_delete=django.db.models.deletion.PROTECT, to="customers.customer"
            ),
        ),
        migrations.AddField(
            model_name="appointment",
            name="time_zone",
            field=models.CharField(default="UTC", max_length=64),
        ),
        migrations.AddField(
            model_name="appointment",
            name="source",
            field=models.CharField(
                choices=[("legacy", "Legacy"), ("dashboard", "Dashboard"), ("api", "Api")],
                default="legacy",
                max_length=16,
            ),
        ),
        migrations.AddConstraint(
            model_name="appointment",
            constraint=models.CheckConstraint(
                condition=models.Q(source__in=("legacy", "dashboard", "api")),
                name="booking_appointment_source",
            ),
        ),
        migrations.RunPython(snapshot_existing_location_zones, migrations.RunPython.noop),
    ]
