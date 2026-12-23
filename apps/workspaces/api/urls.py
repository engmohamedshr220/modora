from django.urls import path

from apps.workspaces.api.settings_views import current_workspace_endpoint
from apps.workspaces.api.views import workspace_endpoint

urlpatterns = [
    path("workspaces/current", current_workspace_endpoint),
    path("workspaces", workspace_endpoint, {"operation": "create"}),
    path("workspaces/owned", workspace_endpoint, {"operation": "owned"}),
]
