from django.db import migrations, models
from django.db.models import Q


class Migration(migrations.Migration):
    dependencies = [("booking", "0014_appointment_waitlist")]

    operations = [
        migrations.AddField(
            model_name="occurrence",
            name="capacity_released_through",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddIndex(
            model_name="capacitybooking",
            index=models.Index(
                fields=("workspace", "occurrence", "hold_expires_at", "id"),
                condition=Q(status="held"),
                name="booking_cap_occ_expiry_idx",
            ),
        ),
    ]
