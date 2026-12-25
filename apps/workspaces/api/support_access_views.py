"""HTTP API views for owner-scoped audit history and audited support inspection."""

from __future__ import annotations

import json

from django.core.exceptions import RequestDataTooBig
from django.http import JsonResponse
from django.middleware.csrf import CsrfViewMiddleware
from django.views.decorators.csrf import csrf_exempt

from apps.identity.api.session_transport import permitted
from apps.identity.api.transport import unique_object
from apps.identity.application.ports import AuthenticationRequired
from apps.identity.application.sessions import current_account_id
from apps.workspaces.api.transport import settings_scope, workspace_problem
from apps.workspaces.application.ports import Unavailable
from apps.workspaces.application.support_access import (
    SupportAccessDenied,
    SupportAccessService,
    SupportAccessValidation,
)

MAX_INSPECT_BODY_BYTES = 4096
ALLOWED_AUDIT_QUERY_PARAMS = frozenset({"action", "limit", "cursor"})


def support_access_service() -> SupportAccessService:
    return SupportAccessService(current_account_id)


def _no_store_json(payload: dict, *, status: int = 200) -> JsonResponse:
    response = JsonResponse(payload, status=status)
    response["Cache-Control"] = "no-store"
    return response


def _map_support_error(request, error: Exception):
    if isinstance(error, AuthenticationRequired):
        response = workspace_problem(request, "authentication_required")
    elif isinstance(error, SupportAccessDenied):
        response = workspace_problem(request, "permission_denied")
    elif isinstance(error, SupportAccessValidation):
        response = workspace_problem(request, "validation_error", fields=error.errors)
    elif isinstance(error, Unavailable):
        response = workspace_problem(request, "service_unavailable", retry=error.retry_after)
    else:
        response = workspace_problem(request, "internal_error")
    response["Cache-Control"] = "no-store"
    return response


def _reject_bearer(request):
    if request.headers.get("Authorization") is not None:
        response = workspace_problem(request, "permission_denied")
        response["Cache-Control"] = "no-store"
        return response
    return None


@csrf_exempt
def workspace_audit_entries_endpoint(request):
    if request.method != "GET":
        response = workspace_problem(request, "method_not_allowed", allow="GET")
        response["Cache-Control"] = "no-store"
        return response
    bearer_rejected = _reject_bearer(request)
    if bearer_rejected is not None:
        return bearer_rejected
    if not permitted(request):
        response = workspace_problem(request, "permission_denied")
        response["Cache-Control"] = "no-store"
        return response
    workspace_id, rejected = settings_scope(request)
    if rejected is not None:
        rejected["Cache-Control"] = "no-store"
        return rejected

    unknown_params = set(request.GET.keys()) - ALLOWED_AUDIT_QUERY_PARAMS
    if unknown_params:
        response = workspace_problem(
            request,
            "validation_error",
            fields=[(name, "invalid") for name in sorted(unknown_params)],
        )
        response["Cache-Control"] = "no-store"
        return response

    try:
        if int(request.META.get("CONTENT_LENGTH") or 0) or request.read(1):
            response = workspace_problem(request, "validation_error", fields=[("body", "invalid")])
            response["Cache-Control"] = "no-store"
            return response
    except (ValueError, RequestDataTooBig):
        response = workspace_problem(request, "validation_error", fields=[("body", "invalid")])
        response["Cache-Control"] = "no-store"
        return response

    try:
        page = support_access_service().list_audit_entries(
            request.COOKIES.get("modora_session"),
            workspace_id,
            action=request.GET.get("action"),
            limit=request.GET.get("limit"),
            cursor=request.GET.get("cursor"),
        )
        return _no_store_json(page)
    except Exception as error:  # noqa: BLE001
        return _map_support_error(request, error)


def _parse_inspect_body(request):
    if request.content_type != "application/json":
        response = workspace_problem(request, "unsupported_media_type")
        response["Cache-Control"] = "no-store"
        return None, response
    try:
        length = int(request.META.get("CONTENT_LENGTH") or 0)
        if length < 0:
            raise ValueError
        if length > MAX_INSPECT_BODY_BYTES:
            response = workspace_problem(request, "payload_too_large")
            response["Cache-Control"] = "no-store"
            return None, response
        body = request.read(MAX_INSPECT_BODY_BYTES + 1)
        if len(body) > MAX_INSPECT_BODY_BYTES:
            response = workspace_problem(request, "payload_too_large")
            response["Cache-Control"] = "no-store"
            return None, response
        data = json.loads(body.decode("utf-8"), object_pairs_hook=unique_object)
    except (ValueError, UnicodeError, RequestDataTooBig, RecursionError):
        response = workspace_problem(request, "validation_error", fields=[("body", "invalid")])
        response["Cache-Control"] = "no-store"
        return None, response

    if not isinstance(data, dict) or set(data) - {"scope", "reason"}:
        response = workspace_problem(request, "validation_error", fields=[("body", "invalid")])
        response["Cache-Control"] = "no-store"
        return None, response
    if "scope" not in data or "reason" not in data:
        missing = [(field, "required") for field in ("scope", "reason") if field not in data]
        response = workspace_problem(request, "validation_error", fields=missing)
        response["Cache-Control"] = "no-store"
        return None, response
    return data, None


@csrf_exempt
def workspace_support_inspect_endpoint(request):
    if request.method != "POST":
        response = workspace_problem(request, "method_not_allowed", allow="POST")
        response["Cache-Control"] = "no-store"
        return response
    bearer_rejected = _reject_bearer(request)
    if bearer_rejected is not None:
        return bearer_rejected
    csrf_rejected = CsrfViewMiddleware(lambda r: None).process_view(request, lambda r: None, (), {})
    if csrf_rejected is not None:
        csrf_rejected["Cache-Control"] = "no-store"
        return csrf_rejected
    if not permitted(request):
        response = workspace_problem(request, "permission_denied")
        response["Cache-Control"] = "no-store"
        return response
    workspace_id, rejected = settings_scope(request)
    if rejected is not None:
        rejected["Cache-Control"] = "no-store"
        return rejected

    data, body_rejected = _parse_inspect_body(request)
    if body_rejected is not None:
        return body_rejected

    try:
        result = support_access_service().inspect_workspace(
            request.COOKIES.get("modora_session"),
            workspace_id,
            scope=data["scope"],
            reason=data["reason"],
            request_id=getattr(request, "modora_request_id", None),
        )
        return _no_store_json(result)
    except Exception as error:  # noqa: BLE001
        return _map_support_error(request, error)
