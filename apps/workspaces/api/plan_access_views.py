import json

from django.core.exceptions import RequestDataTooBig
from django.http import JsonResponse
from django.middleware.csrf import CsrfViewMiddleware
from django.views.decorators.csrf import csrf_exempt

from apps.catalog.application.services import _count_active_services
from apps.identity.api.transport import source_address
from apps.identity.application.ports import AuthenticationRequired
from apps.identity.bootstrap import session_service
from apps.integrations.api.credentials import BEARER, secure_transport
from apps.integrations.application.credential_types import (
    CredentialAuthenticationRequired,
    CredentialRateLimited,
    CredentialUnavailable,
)
from apps.integrations.bootstrap import credential_authentication
from apps.workspaces.api.transport import settings_guard, settings_scope, workspace_problem
from apps.workspaces.application.plan_access import PlanAccessService, PlanAccessValidation
from apps.workspaces.application.ports import SettingsNotFound, StaleSettings, Unavailable
from modora.api.transport import problem_response

READ_SCOPE = "workspace_settings:read"
MAX_BODY_BYTES = 2048


def _plan_access_service() -> PlanAccessService:
    return PlanAccessService(session_service(), count_services=_count_active_services)


def _no_store(response):
    response["Cache-Control"] = "no-store"
    return response


def _bearer_unauthorized(request):
    response = workspace_problem(request, "authentication_required")
    response["WWW-Authenticate"] = "Bearer"
    return _no_store(response)


def _handle_bearer(request):
    if request.method != "GET":
        return _no_store(workspace_problem(request, "method_not_allowed", allow="GET"))
    if (
        not secure_transport(request)
        or request.COOKIES.get("modora_session")
        or request.headers.get("Modora-Workspace") is not None
    ):
        return _no_store(workspace_problem(request, "permission_denied"))
    if request.GET:
        return _no_store(
            workspace_problem(request, "validation_error", fields=[("body", "invalid")])
        )
    try:
        if int(request.META.get("CONTENT_LENGTH") or 0) or request.read(1):
            return _no_store(
                workspace_problem(request, "validation_error", fields=[("body", "invalid")])
            )
    except (ValueError, RequestDataTooBig):
        return _no_store(
            workspace_problem(request, "validation_error", fields=[("body", "invalid")])
        )

    match = BEARER.fullmatch(request.headers.get("Authorization", ""))
    if not match:
        return _bearer_unauthorized(request)

    try:
        credential = credential_authentication().authenticate_credential(
            match.group(1), source=source_address(request)
        )
    except CredentialAuthenticationRequired:
        return _bearer_unauthorized(request)
    except CredentialRateLimited as error:
        return _no_store(workspace_problem(request, "rate_limited", retry=error.retry_after))
    except CredentialUnavailable:
        return _no_store(workspace_problem(request, "service_unavailable"))

    if READ_SCOPE not in credential.scopes:
        return _no_store(workspace_problem(request, "permission_denied"))

    try:
        snapshot = _plan_access_service().read_by_credential(credential.workspace_id)
        response = JsonResponse(snapshot.body)
        response["ETag"] = snapshot.etag
        return _no_store(response)
    except SettingsNotFound:
        return _no_store(workspace_problem(request, "not_found"))
    except Unavailable as error:
        return _no_store(workspace_problem(request, "service_unavailable", retry=error.retry_after))
    except Exception:  # noqa: BLE001
        return _no_store(workspace_problem(request, "internal_error"))


def _parse_module_toggle(request):
    if_match = request.headers.get("If-Match")
    if not if_match:
        return None, _no_store(
            problem_response(
                request,
                "precondition_required",
                428,
                "If-Match header is required.",
                "ترويسة If-Match مطلوبة.",
            )
        )
    try:
        raw = request.read(MAX_BODY_BYTES + 1)
    except RequestDataTooBig:
        return None, _no_store(
            problem_response(
                request,
                "payload_too_large",
                413,
                "Request body is too large.",
                "حجم الطلب كبير جدًا.",
            )
        )
    if len(raw) > MAX_BODY_BYTES:
        return None, _no_store(
            problem_response(
                request,
                "payload_too_large",
                413,
                "Request body is too large.",
                "حجم الطلب كبير جدًا.",
            )
        )
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None, _no_store(
            workspace_problem(request, "validation_error", fields=[("body", "invalid")])
        )
    if not isinstance(data, dict):
        return None, _no_store(
            workspace_problem(request, "validation_error", fields=[("body", "invalid")])
        )
    module_code = data.get("module_code")
    is_enabled = data.get("is_enabled")
    if not isinstance(module_code, str) or type(is_enabled) is not bool:
        return None, _no_store(
            workspace_problem(request, "validation_error", fields=[("body", "invalid")])
        )
    return (module_code, is_enabled, if_match.strip()), None


@csrf_exempt
def workspace_plan_access_endpoint(request):
    if request.headers.get("Authorization") is not None:
        return _handle_bearer(request)

    if request.method == "PATCH":
        csrf_rejected = CsrfViewMiddleware(lambda r: None).process_view(
            request, lambda r: None, (), {}
        )
        if csrf_rejected is not None:
            return csrf_rejected

    rejected = settings_guard(request)
    if rejected is not None:
        return rejected
    workspace_id, rejected = settings_scope(request)
    if rejected is not None:
        return rejected

    service = _plan_access_service()
    token = request.COOKIES.get("modora_session")

    try:
        if request.method == "GET":
            snapshot = service.read(token, workspace_id)
        else:
            parsed, parse_error = _parse_module_toggle(request)
            if parse_error is not None:
                return parse_error
            module_code, is_enabled, expected_etag = parsed
            snapshot = service.update_module_enabled(
                token,
                workspace_id,
                module_code=module_code,
                is_enabled=is_enabled,
                expected_etag=expected_etag,
                request_id=request.modora_request_id,
            )
        response = JsonResponse(snapshot.body)
        response["ETag"] = snapshot.etag
        return _no_store(response)
    except AuthenticationRequired:
        return _no_store(workspace_problem(request, "authentication_required"))
    except SettingsNotFound:
        return _no_store(workspace_problem(request, "not_found"))
    except PlanAccessValidation as error:
        return _no_store(workspace_problem(request, "validation_error", fields=error.errors))
    except StaleSettings:
        return _no_store(workspace_problem(request, "precondition_failed"))
    except Unavailable as error:
        return _no_store(workspace_problem(request, "service_unavailable", retry=error.retry_after))
    except Exception:  # noqa: BLE001
        return _no_store(workspace_problem(request, "internal_error"))
