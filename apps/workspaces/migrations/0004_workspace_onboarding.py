import uuid

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("workspaces", "0003_workspaceauditentry"),
    ]

    operations = [
        migrations.CreateModel(
            name="WorkspaceOnboarding",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4, editable=False, primary_key=True, serialize=False
                    ),
                ),
                (
                    "status",
                    models.CharField(
                        choices=[("in_progress", "in_progress"), ("confirmed", "confirmed")],
                        default="in_progress",
                        max_length=16,
                    ),
                ),
                ("current_step", models.CharField(default="profile", max_length=40)),
                ("selected_modules", models.JSONField(default=list)),
                ("draft_payload", models.JSONField(default=dict)),
                ("confirmed_at", models.DateTimeField(blank=True, null=True)),
                ("version", models.PositiveIntegerField(default=1)),
                ("created_at", models.DateTimeField()),
                ("updated_at", models.DateTimeField()),
                (
                    "workspace",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="onboarding",
                        to="workspaces.workspace",
                    ),
                ),
            ],
            options={
                "constraints": [
                    models.CheckConstraint(
                        condition=models.Q(("status__in", ["in_progress", "confirmed"])),
                        name="workspace_onboarding_valid_status",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(("version__gte", 1)),
                        name="workspace_onboarding_positive_version",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(
                            ("confirmed_at__isnull", True), ("status", "in_progress")
                        )
                        | models.Q(("confirmed_at__isnull", False), ("status", "confirmed")),
                        name="workspace_onboarding_confirmed_at_matches_status",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(("updated_at__gte", models.F("created_at"))),
                        name="workspace_onboarding_valid_timestamps",
                    ),
                ],
            },
        ),
    ]
