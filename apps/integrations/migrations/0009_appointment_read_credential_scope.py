from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("integrations", "0008_booking_policy_credential_scopes"),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name="apicredential",
            name="api_cred_valid_scopes",
        ),
        migrations.AddConstraint(
            model_name="apicredential",
            constraint=models.CheckConstraint(
                condition=models.Q(scope_mask__gte=1, scope_mask__lte=511),
                name="api_cred_valid_scopes",
            ),
        ),
    ]
