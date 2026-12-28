# Generated for P10 Payments and Billing

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("integrations", "0018_follow_up_credential_scopes"),
        ("workspaces", "0016_billing_payments_entitlements_and_audit"),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name="apicredential",
            name="api_cred_valid_scopes",
        ),
        migrations.AddConstraint(
            model_name="apicredential",
            constraint=models.CheckConstraint(
                condition=models.Q(("scope_mask__gte", 1), ("scope_mask__lte", 1073741823)),
                name="api_cred_valid_scopes",
            ),
        ),
    ]
