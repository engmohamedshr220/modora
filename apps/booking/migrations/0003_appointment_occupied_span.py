from datetime import timedelta

from django.db import migrations, models
from django.db.models.lookups import LessThanOrEqual


class Migration(migrations.Migration):
    dependencies = [("booking", "0002_appointment")]

    operations = [
        migrations.AddConstraint(
            model_name="appointment",
            constraint=models.CheckConstraint(
                condition=LessThanOrEqual(
                    models.F("occupied_end") - models.F("occupied_start"),
                    models.Value(timedelta(hours=72)),
                ),
                name="booking_appointment_occupied_span",
            ),
        )
    ]
