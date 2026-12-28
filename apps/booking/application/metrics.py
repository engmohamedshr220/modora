from django.db.models import Count, Min, Q

from apps.booking.application.authority import BookingNotFound, map_booking_dependencies
from apps.booking.domain.metrics import FunnelMilestones, build_onboarding_metrics_summary
from apps.booking.models import Appointment
from apps.catalog.models import ProfessionalProfile
from apps.integrations.domain.credentials import WORKSPACE_METRICS_READ
from apps.workspaces.domain.permissions import READ_WORKSPACE_METRICS
from apps.workspaces.models import Workspace, WorkspaceOnboarding

METRICS_CREDENTIAL_SCOPE = WORKSPACE_METRICS_READ


class OnboardingMetricsService:
    """Compute privacy-safe aggregate onboarding and booking funnel metrics."""

    def __init__(self, authority):
        self.authority = authority

    def read(self, actor, workspace_id):
        with map_booking_dependencies():
            self.authority.authorize(
                actor,
                workspace_id,
                READ_WORKSPACE_METRICS,
                credential_scope=METRICS_CREDENTIAL_SCOPE,
            )
            workspace = Workspace.objects.filter(id=workspace_id).values("created_at").first()
            if workspace is None:
                raise BookingNotFound

            onboarding = (
                WorkspaceOnboarding.objects.filter(workspace_id=workspace_id)
                .values("confirmed_at")
                .first()
            )
            onboarding_confirmed = onboarding["confirmed_at"] if onboarding else None

            profile = (
                ProfessionalProfile.objects.filter(workspace_id=workspace_id)
                .values("published_at")
                .first()
            )
            profile_published = profile["published_at"] if profile else None

            agg = Appointment.objects.filter(workspace_id=workspace_id).aggregate(
                total_appointments=Count("id"),
                completed_appointments=Count("id", filter=Q(status="completed")),
                first_appointment_created=Min("created_at"),
                first_appointment_completed=Min("updated_at", filter=Q(status="completed")),
            )

            milestones = FunnelMilestones(
                workspace_created=workspace["created_at"],
                onboarding_confirmed=onboarding_confirmed,
                profile_published=profile_published,
                first_appointment_created=agg["first_appointment_created"],
                first_appointment_completed=agg["first_appointment_completed"],
                total_appointments=agg["total_appointments"] or 0,
                completed_appointments=agg["completed_appointments"] or 0,
            )
            return build_onboarding_metrics_summary(str(workspace_id), milestones)
