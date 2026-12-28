from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("payments", "0001_initial")]

    operations = [
        migrations.AddIndex(
            model_name="paymentattempt",
            index=models.Index(
                fields=["workspace", "billing_record_id"],
                include=["amount_minor", "status"],
                condition=models.Q(status__in=("pending", "unknown")),
                name="pay_attempt_active_bill_idx",
            ),
        ),
        migrations.AddField(
            model_name="refund",
            name="verification_checked_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddIndex(
            model_name="refund",
            index=models.Index(
                fields=["verification_checked_at", "created_at", "id"],
                condition=models.Q(status__in=("pending", "unknown")),
                name="pay_refund_verification_idx",
            ),
        ),
    ]
