"""Seed isolated synthetic CRM records for the local staging browser check."""

from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone

from apps.crm.domain.pipeline import default_stages
from apps.crm.models import Lead, Pipeline, PipelineStage
from apps.identity.models import PlatformAccount
from apps.workspaces.application.entitlements import grant_crm
from apps.workspaces.models import Branch, Membership, Workspace


def _create_account(email, password, now):
    credential = get_user_model().objects.create_user(username=email, password=password)
    return PlatformAccount.objects.create(
        credential=credential,
        email=email,
        canonical_email=email,
        verified_at=now,
        created_at=now,
        updated_at=now,
    )


def seed_crm(owner_email, owner_password, provider_email, provider_password):
    now = timezone.now()
    with transaction.atomic():
        owner = _create_account(owner_email, owner_password, now)
        workspace = Workspace.objects.create(
            owner=owner,
            name="CRM Lead Test Clinic",
            default_locale="en",
            currency="EGP",
            time_zone="Africa/Cairo",
        )
        Membership.objects.create(workspace=workspace, user=owner, role="owner", status="active")
        grant_crm(workspace.id)

        branch = Branch.objects.create(
            workspace=workspace,
            name={"en": "Lead Sales Branch", "ar": "فرع المبيعات"},
            code="lead-sales",
            created_at=now,
            updated_at=now,
        )
        assignee_email = "crm-assignee@example.invalid"
        assignee_account = _create_account(assignee_email, None, now)
        assignee = Membership.objects.create(
            workspace=workspace,
            user=assignee_account,
            role="receptionist",
            status="active",
            branch=branch,
        )
        assigned_lead = Lead.objects.create(
            workspace=workspace,
            branch=branch,
            full_name="Synthetic assigned filter lead",
            email="assigned-filter@example.invalid",
            source="referral",
            assignee_membership=assignee,
            created_at=now,
            updated_at=now,
        )
        follow_up_lead = Lead.objects.create(
            workspace=workspace,
            branch=branch,
            full_name="Synthetic follow-up contact",
            email="follow-up-contact@example.invalid",
            source="manual",
            created_at=now,
            updated_at=now,
        )
        pipeline = Pipeline.objects.create(
            workspace=workspace,
            version=0,
            created_at=now,
            updated_at=now,
        )
        PipelineStage.objects.bulk_create(
            [PipelineStage(pipeline=pipeline, **stage) for stage in default_stages()]
        )
        provider_account = _create_account(provider_email, provider_password, now)
        provider = Membership.objects.create(
            workspace=workspace,
            user=provider_account,
            role="provider",
            status="active",
            branch=branch,
        )

        other_owner = _create_account("crm-other-owner@example.invalid", None, now)
        other_workspace = Workspace.objects.create(
            owner=other_owner,
            name="Other CRM Clinic",
            default_locale="en",
            currency="EGP",
            time_zone="Africa/Cairo",
        )
        Membership.objects.create(
            workspace=other_workspace,
            user=other_owner,
            role="owner",
            status="active",
        )
        grant_crm(other_workspace.id)
        other_lead = Lead.objects.create(
            workspace=other_workspace,
            full_name="Other workspace synthetic lead",
            email="other-workspace-lead@example.invalid",
            source="manual",
            created_at=now,
            updated_at=now,
        )

    return {
        "workspace_id": str(workspace.id),
        "branch_id": str(branch.id),
        "assignee_id": str(assignee.id),
        "deal_lead_id": str(assigned_lead.id),
        "follow_up_lead_id": str(follow_up_lead.id),
        "provider_id": str(provider.id),
        "provider_email": provider_email,
        "other_workspace_id": str(other_workspace.id),
        "other_lead_id": str(other_lead.id),
    }
