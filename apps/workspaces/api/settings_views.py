from django.core.exceptions import RequestDataTooBig
from django.http import JsonResponse
from django.middleware.csrf import CsrfViewMiddleware
from django.views.decorators.csrf import csrf_exempt

from apps.identity.api.transport import source_address
from apps.identity.application.ports import AuthenticationRequired
from apps.integrations.api.credentials import BEARER, secure_transport
from apps.integrations.application.credential_types import (
    CredentialAuthenticationRequired,
    CredentialRateLimited,
    CredentialUnavailable,
)
from apps.integrations.application.idempotency import (
    IdempotencyInProgress,
    IdempotencyKeyInvalid,
    IdempotencyKeyReused,
)
from apps.integrations.bootstrap import credential_authentication
from apps.workspaces.api.serializers import parse_settings
from apps.workspaces.api.transport import settings_guard, settings_scope, workspace_problem
from apps.workspaces.application.ports import (
    RateLimited,
    SettingsNotFound,
    SettingsValidation,
    StaleSettings,
    Unavailable,
)
from apps.workspaces.bootstrap import settings_service

READ_SCOPE = "workspace_settings:read"
WRITE_SCOPE = "workspace_settings:write"


def _bearer_unauthorized(request):
    response = workspace_problem(request, "authentication_required")
    response["WWW-Authenticate"] = "Bearer"
    return response


def _handle_bearer(request):
    if request.method not in ("GET", "PATCH"):
        return workspace_problem(request, "method_not_allowed", allow="GET, PATCH")
    if (
        not secure_transport(request)
        or request.COOKIES.get("modora_session")
        or request.headers.get("Modora-Workspace") is not None
    ):
        return workspace_problem(request, "permission_denied")
    if request.GET:
        return workspace_problem(request, "validation_error", fields=[("body", "invalid")])
    if request.method == "GET":
        try:
            if int(request.META.get("CONTENT_LENGTH") or 0) or request.read(1):
                return workspace_problem(request, "validation_error", fields=[("body", "invalid")])
        except (ValueError, RequestDataTooBig):
            return workspace_problem(request, "validation_error", fields=[("body", "invalid")])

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
        return workspace_problem(request, "rate_limited", retry=error.retry_after)
    except CredentialUnavailable:
        return workspace_problem(request, "service_unavailable")

    required_scope = READ_SCOPE if request.method == "GET" else WRITE_SCOPE
    if required_scope not in credential.scopes:
        return workspace_problem(request, "permission_denied")

    values = None
    if request.method == "PATCH":
        values, rejected = parse_settings(request)
        if rejected is not None:
            return rejected

    try:
        service = settings_service()
        if values is None:
            snapshot = service.read_by_credential(credential.workspace_id)
            replayed = False
        else:
            data, tag = values
            snapshot, replayed = service.update_by_credential(
                credential.credential_id,
                credential.workspace_id,
                data,
                tag,
                request.modora_request_id,
                idempotency_key=request.headers.get("Idempotency-Key"),
            )
        response = JsonResponse(snapshot.body)
        response["ETag"] = snapshot.etag
        if replayed:
            response["Idempotent-Replayed"] = "true"
        return response
    except SettingsNotFound:
        return workspace_problem(request, "not_found")
    except SettingsValidation as error:
        return workspace_problem(request, "validation_error", fields=error.errors)
    except IdempotencyKeyInvalid:
        return workspace_problem(
            request, "validation_error", fields=[("idempotency_key", "invalid")]
        )
    except IdempotencyKeyReused:
        return workspace_problem(request, "idempotency_key_reused")
    except IdempotencyInProgress:
        return workspace_problem(request, "idempotency_in_progress", retry=1)
    except StaleSettings:
        return workspace_problem(request, "precondition_failed")
    except RateLimited as error:
        return workspace_problem(request, "rate_limited", retry=error.retry_after)
    except Unavailable as error:
        return workspace_problem(request, "service_unavailable", retry=error.retry_after)
    except Exception:  # noqa: BLE001
        return workspace_problem(request, "internal_error")


@csrf_exempt
def current_workspace_endpoint(request):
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
    values = None
    if request.method == "PATCH":
        values, rejected = parse_settings(request)
        if rejected is not None:
            return rejected
    try:
        service = settings_service()
        token = request.COOKIES.get("modora_session")
        if values is None:
            snapshot = service.read(token, workspace_id)
        else:
            data, tag = values
            snapshot = service.update_workspace_settings(
                token, workspace_id, data, tag, source_address(request), request.modora_request_id
            )
        response = JsonResponse(snapshot.body)
        response["ETag"] = snapshot.etag
        return response
    except AuthenticationRequired:
        return workspace_problem(request, "authentication_required")
    except SettingsNotFound:
        return workspace_problem(request, "not_found")
    except SettingsValidation as error:
        return workspace_problem(request, "validation_error", fields=error.errors)
    except StaleSettings:
        return workspace_problem(request, "precondition_failed")
    except RateLimited as error:
        return workspace_problem(request, "rate_limited", retry=error.retry_after)
    except Unavailable as error:
        return workspace_problem(request, "service_unavailable", retry=error.retry_after)
    except Exception:  # noqa: BLE001
        return workspace_problem(request, "internal_error")
