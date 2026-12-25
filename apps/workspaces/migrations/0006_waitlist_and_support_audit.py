# Hand-checked migration for P5.03 (support inspection audit action) and P5.04 (waitlist).

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("workspaces", "0005_appointment_entitlement"),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name="workspaceauditentry",
            name="workspace_audit_valid_action",
        ),
        migrations.AddConstraint(
            model_name="workspaceauditentry",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    action__in=[
                        "workspace.created",
                        "workspace.settings_updated",
                        "workspace.support_inspected",
                    ]
                ),
                name="workspace_audit_valid_action",
            ),
        ),
        migrations.CreateModel(
            name="WaitlistEntry",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("fingerprint", models.CharField(max_length=64, unique=True)),
                ("email", models.EmailField(max_length=254)),
                ("locale", models.CharField(default="en", max_length=2)),
                ("offering_slug", models.CharField(max_length=64)),
                ("consent_given_at", models.DateTimeField(auto_now_add=True)),
            ],
            options={
                "db_table": "workspaces_waitlist_entry",
            },
        ),
    ]
