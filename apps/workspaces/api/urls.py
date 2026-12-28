from django.urls import path

from apps.workspaces.api.onboarding_views import (
    onboarding_confirm_endpoint,
    onboarding_endpoint,
)
from apps.workspaces.api.organization_views import (
    branch_archive_endpoint,
    branch_detail_endpoint,
    branches_collection_endpoint,
    department_archive_endpoint,
    department_detail_endpoint,
    departments_collection_endpoint,
)
from apps.workspaces.api.plan_access_views import workspace_plan_access_endpoint
from apps.workspaces.api.settings_views import current_workspace_endpoint
from apps.workspaces.api.staff_views import (
    accessible_workspaces_endpoint,
    membership_detail_endpoint,
    membership_revoke_endpoint,
    memberships_endpoint,
    staff_invitation_accept_endpoint,
    staff_invitation_revoke_endpoint,
    staff_invitations_endpoint,
)
from apps.workspaces.api.support_access_views import (
    workspace_audit_entries_endpoint,
    workspace_support_inspect_endpoint,
)
from apps.workspaces.api.views import workspace_endpoint
from apps.workspaces.api.waitlist_views import PublicOfferingsView, PublicWaitlistView

urlpatterns = [
    path("workspaces/current", current_workspace_endpoint),
    path("workspaces", workspace_endpoint, {"operation": "create"}),
    path("workspaces/owned", workspace_endpoint, {"operation": "owned"}),
    path("workspaces/accessible", accessible_workspaces_endpoint),
    path("memberships", memberships_endpoint),
    path("memberships/<str:id>", membership_detail_endpoint),
    path("memberships/<str:id>/revoke", membership_revoke_endpoint),
    path("staff_invitations", staff_invitations_endpoint),
    path("staff_invitations/accept", staff_invitation_accept_endpoint),
    path("staff_invitations/<str:id>/revoke", staff_invitation_revoke_endpoint),
    path("branches", branches_collection_endpoint),
    path("branches/<str:id>", branch_detail_endpoint),
    path("branches/<str:id>/archive", branch_archive_endpoint),
    path("departments", departments_collection_endpoint),
    path("departments/<str:id>", department_detail_endpoint),
    path("departments/<str:id>/archive", department_archive_endpoint),
    path("workspace_plan_access", workspace_plan_access_endpoint),
    path("workspace_audit_entries", workspace_audit_entries_endpoint),
    path("workspace_support_access/inspect", workspace_support_inspect_endpoint),
    path("onboarding", onboarding_endpoint),
    path("onboarding/confirm", onboarding_confirm_endpoint),
    path("public/offerings", PublicOfferingsView.as_view(), name="public-offerings"),
    path("public/waitlist", PublicWaitlistView.as_view(), name="public-waitlist"),
]
