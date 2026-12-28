# Generated for P12 Legal Practice credential scopes (2^34..2^39)

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("integrations", "0020_orders_credential_scopes_bigint"),
        ("workspaces", "0018_legal_entitlement_and_audit"),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name="apicredential",
            name="api_cred_valid_scopes",
        ),
        migrations.AddConstraint(
            model_name="apicredential",
            constraint=models.CheckConstraint(
                condition=models.Q(("scope_mask__gte", 1), ("scope_mask__lte", 1099511627775)),
                name="api_cred_valid_scopes",
            ),
        ),
    ]
