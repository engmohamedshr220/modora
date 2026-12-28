from django.urls import path

from apps.legal.api.case_views import (
    case_action_endpoint,
    case_detail_endpoint,
    case_parties_collection_endpoint,
    case_party_detail_endpoint,
    cases_collection_endpoint,
)
from apps.legal.api.document_views import (
    case_document_archive_endpoint,
    case_document_detail_endpoint,
    case_document_download_endpoint,
    case_document_grant_detail_endpoint,
    case_document_grants_collection_endpoint,
    case_documents_collection_endpoint,
)
from apps.legal.api.task_views import (
    case_task_action_endpoint,
    case_task_detail_endpoint,
    case_tasks_collection_endpoint,
    workspace_case_tasks_endpoint,
)

urlpatterns = [
    path("cases", cases_collection_endpoint),
    path("cases/<uuid:case_id>", case_detail_endpoint),
    path("cases/<uuid:case_id>/start", case_action_endpoint, {"action": "start"}),
    path("cases/<uuid:case_id>/hold", case_action_endpoint, {"action": "hold"}),
    path("cases/<uuid:case_id>/close", case_action_endpoint, {"action": "close"}),
    path("cases/<uuid:case_id>/reopen", case_action_endpoint, {"action": "reopen"}),
    path("cases/<uuid:case_id>/archive", case_action_endpoint, {"action": "archive"}),
    path("cases/<uuid:case_id>/parties", case_parties_collection_endpoint),
    path("cases/<uuid:case_id>/parties/<uuid:party_id>", case_party_detail_endpoint),
    path("cases/<uuid:case_id>/documents", case_documents_collection_endpoint),
    path("cases/<uuid:case_id>/documents/<uuid:document_id>", case_document_detail_endpoint),
    path(
        "cases/<uuid:case_id>/documents/<uuid:document_id>/download",
        case_document_download_endpoint,
    ),
    path(
        "cases/<uuid:case_id>/documents/<uuid:document_id>/archive",
        case_document_archive_endpoint,
    ),
    path(
        "cases/<uuid:case_id>/documents/<uuid:document_id>/grants",
        case_document_grants_collection_endpoint,
    ),
    path(
        "cases/<uuid:case_id>/documents/<uuid:document_id>/grants/<uuid:grant_id>",
        case_document_grant_detail_endpoint,
    ),
    path("cases/<uuid:case_id>/tasks", case_tasks_collection_endpoint),
    path("case_tasks", workspace_case_tasks_endpoint),
    path("case_tasks/<uuid:task_id>", case_task_detail_endpoint),
    path("case_tasks/<uuid:task_id>/start", case_task_action_endpoint, {"action": "start"}),
    path("case_tasks/<uuid:task_id>/complete", case_task_action_endpoint, {"action": "complete"}),
    path("case_tasks/<uuid:task_id>/cancel", case_task_action_endpoint, {"action": "cancel"}),
]
