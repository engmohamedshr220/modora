from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("orders", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="order",
            name="public_account_id",
            field=models.UUIDField(blank=True, null=True),
        ),
        migrations.AddIndex(
            model_name="order",
            index=models.Index(
                condition=models.Q(("public_account_id__isnull", False)),
                fields=["workspace", "public_account_id", "-submitted_at", "-id"],
                name="order_public_account_idx",
            ),
        ),
        migrations.AddConstraint(
            model_name="order",
            constraint=models.CheckConstraint(
                condition=models.Q(("public_account_id__isnull", True))
                | models.Q(("source", "public")),
                name="order_public_account_shape",
            ),
        ),
    ]
