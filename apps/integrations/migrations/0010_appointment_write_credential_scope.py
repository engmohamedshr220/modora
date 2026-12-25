from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("integrations", "0009_appointment_read_credential_scope")]

    operations = [
        migrations.RemoveConstraint(
            model_name="apicredential",
            name="api_cred_valid_scopes",
        ),
        migrations.AddConstraint(
            model_name="apicredential",
            constraint=models.CheckConstraint(
                condition=models.Q(scope_mask__gte=1, scope_mask__lte=1023),
                name="api_cred_valid_scopes",
            ),
        ),
    ]
