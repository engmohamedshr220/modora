from django.urls import path

from apps.workspaces.api.onboarding_views import (
    onboarding_confirm_endpoint,
    onboarding_endpoint,
)
from apps.workspaces.api.plan_access_views import workspace_plan_access_endpoint
from apps.workspaces.api.settings_views import current_workspace_endpoint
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
    path("workspace_plan_access", workspace_plan_access_endpoint),
    path("workspace_audit_entries", workspace_audit_entries_endpoint),
    path("workspace_support_access/inspect", workspace_support_inspect_endpoint),
    path("onboarding", onboarding_endpoint),
    path("onboarding/confirm", onboarding_confirm_endpoint),
    path("public/offerings", PublicOfferingsView.as_view(), name="public-offerings"),
    path("public/waitlist", PublicWaitlistView.as_view(), name="public-waitlist"),
]
