# Generated for P11 Menus and Orders (widens scope_mask to 64-bit integer)

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("integrations", "0019_billing_payments_credential_scopes"),
        ("workspaces", "0017_orders_entitlement_and_audit"),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name="apicredential",
            name="api_cred_valid_scopes",
        ),
        migrations.AlterField(
            model_name="apicredential",
            name="scope_mask",
            field=models.PositiveBigIntegerField(),
        ),
        migrations.AddConstraint(
            model_name="apicredential",
            constraint=models.CheckConstraint(
                condition=models.Q(("scope_mask__gte", 1), ("scope_mask__lte", 17179869183)),
                name="api_cred_valid_scopes",
            ),
        ),
    ]
