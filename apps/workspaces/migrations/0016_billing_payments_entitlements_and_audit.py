# Generated for P10 Payments and Billing

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("workspaces", "0015_follow_up_audit"),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name="workspaceentitlement",
            name="workspace_entitlement_valid_module_limit",
        ),
        migrations.AddConstraint(
            model_name="workspaceentitlement",
            constraint=models.CheckConstraint(
                condition=(
                    models.Q(
                        module_code__in=(
                            "professional_profile",
                            "appointment_booking",
                            "resource_management",
                            "capacity_booking",
                            "crm",
                            "billing",
                            "payments",
                        ),
                        unit_limit__isnull=True,
                    )
                    | models.Q(
                        module_code="service_catalog",
                        unit_limit__isnull=False,
                        unit_limit__gte=0,
                        unit_limit__lte=2147483647,
                    )
                ),
                name="workspace_entitlement_valid_module_limit",
            ),
        ),
        migrations.RemoveConstraint(
            model_name="workspaceauditentry",
            name="workspace_audit_valid_action",
        ),
        migrations.AddConstraint(
            model_name="workspaceauditentry",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    (
                        "action__in",
                        [
                            "workspace.created",
                            "workspace.settings_updated",
                            "workspace.support_inspected",
                            "membership.invited",
                            "membership.invitation_revoked",
                            "membership.accepted",
                            "membership.revoked",
                            "membership.scope_updated",
                            "branch.created",
                            "branch.updated",
                            "branch.archived",
                            "department.created",
                            "department.updated",
                            "department.archived",
                            "resource.created",
                            "resource.updated",
                            "resource.activated",
                            "resource.deactivated",
                            "resource.archived",
                            "occurrence.created",
                            "occurrence.updated",
                            "occurrence.capacity_changed",
                            "occurrence.closed",
                            "occurrence.reopened",
                            "occurrence.cancelled",
                            "capacity_booking.held",
                            "capacity_booking.confirmed",
                            "capacity_booking.cancelled",
                            "capacity_booking.expired",
                            "lead.created",
                            "lead.updated",
                            "deal.created",
                            "deal.stage_changed",
                            "pipeline.updated",
                            "follow_up.created",
                            "follow_up.updated",
                            "follow_up.completed",
                            "follow_up.cancelled",
                            "billing_record.created",
                            "billing_record.updated",
                            "billing_record.issued",
                            "billing_record.voided",
                            "billing_record.settled",
                            "payment_gateway.configured",
                            "payment.initiated",
                            "payment.succeeded",
                            "payment.failed",
                            "payment.reconciled",
                            "payment.late_flagged",
                            "payment.refunded",
                        ],
                    )
                ),
                name="workspace_audit_valid_action",
            ),
        ),
    ]
