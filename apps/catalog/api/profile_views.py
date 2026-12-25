from django.core.exceptions import RequestDataTooBig
from django.http import JsonResponse
from django.middleware.csrf import CsrfViewMiddleware
from django.views.decorators.csrf import csrf_exempt

from apps.catalog.api.serializers import parse_profile_patch
from apps.catalog.api.transport import profile_guard, profile_problem, profile_scope
from apps.catalog.application.ports import (
    ProfileNotFound,
    ProfilePreconditionRequired,
    ProfileSlugConflict,
    ProfileValidation,
    RateLimited,
    StaleProfile,
    Unavailable,
)
from apps.catalog.bootstrap import profile_service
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

READ_SCOPE = "catalog:read"
WRITE_SCOPE = "catalog:write"


def _bearer_unauthorized(request):
    response = profile_problem(request, "authentication_required")
    response["WWW-Authenticate"] = "Bearer"
    return response


def _map_application_error(request, error):
    if isinstance(error, AuthenticationRequired):
        return profile_problem(request, "authentication_required")
    if isinstance(error, ProfileNotFound):
        return profile_problem(request, "not_found")
    if isinstance(error, ProfileValidation):
        return profile_problem(request, "validation_error", fields=error.errors)
    if isinstance(error, ProfileSlugConflict):
        return profile_problem(request, "conflict")
    if isinstance(error, ProfilePreconditionRequired):
        return profile_problem(request, "precondition_required")
    if isinstance(error, StaleProfile):
        return profile_problem(request, "precondition_failed")
    if isinstance(error, IdempotencyKeyInvalid):
        return profile_problem(request, "validation_error", fields=[("idempotency_key", "invalid")])
    if isinstance(error, IdempotencyKeyReused):
        return profile_problem(request, "idempotency_key_reused")
    if isinstance(error, IdempotencyInProgress):
        return profile_problem(request, "idempotency_in_progress", retry=1)
    if isinstance(error, RateLimited):
        return profile_problem(request, "rate_limited", retry=error.retry_after)
    if isinstance(error, Unavailable):
        return profile_problem(request, "service_unavailable", retry=error.retry_after)
    return profile_problem(request, "internal_error")


def _success_response(snapshot, *, replayed=False):
    response = JsonResponse(snapshot.body)
    response["ETag"] = snapshot.etag
    if replayed:
        response["Idempotent-Replayed"] = "true"
    return response


def _handle_bearer(request):
    if request.method not in ("GET", "PATCH"):
        return profile_problem(request, "method_not_allowed", allow="GET, PATCH")
    if (
        not secure_transport(request)
        or request.COOKIES.get("modora_session")
        or request.headers.get("Modora-Workspace") is not None
    ):
        return profile_problem(request, "permission_denied")
    if request.GET:
        return profile_problem(request, "validation_error", fields=[("body", "invalid")])
    if request.method == "GET":
        try:
            if int(request.META.get("CONTENT_LENGTH") or 0) or request.read(1):
                return profile_problem(request, "validation_error", fields=[("body", "invalid")])
        except (ValueError, RequestDataTooBig):
            return profile_problem(request, "validation_error", fields=[("body", "invalid")])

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
        return profile_problem(request, "rate_limited", retry=error.retry_after)
    except CredentialUnavailable:
        return profile_problem(request, "service_unavailable")

    required_scope = READ_SCOPE if request.method == "GET" else WRITE_SCOPE
    if required_scope not in credential.scopes:
        return profile_problem(request, "permission_denied")

    parsed = None
    if request.method == "PATCH":
        parsed, rejected = parse_profile_patch(request)
        if rejected is not None:
            return rejected

    try:
        service = profile_service()
        if parsed is None:
            snapshot = service.read_by_credential(credential.workspace_id)
            return _success_response(snapshot)
        data, expected_etag, idempotency_key = parsed
        snapshot, replayed = service.upsert_by_credential(
            credential.credential_id,
            credential.workspace_id,
            data,
            expected_etag,
            request.modora_request_id,
            idempotency_key=idempotency_key,
        )
        return _success_response(snapshot, replayed=replayed)
    except Exception as error:  # noqa: BLE001
        return _map_application_error(request, error)


@csrf_exempt
def profile_endpoint(request):
    if request.headers.get("Authorization") is not None:
        return _handle_bearer(request)

    if request.method == "PATCH":
        csrf_rejected = CsrfViewMiddleware(lambda r: None).process_view(
            request, lambda r: None, (), {}
        )
        if csrf_rejected is not None:
            return csrf_rejected

    rejected = profile_guard(request)
    if rejected is not None:
        return rejected
    workspace_id, rejected = profile_scope(request)
    if rejected is not None:
        return rejected

    parsed = None
    if request.method == "PATCH":
        parsed, rejected = parse_profile_patch(request)
        if rejected is not None:
            return rejected

    try:
        service = profile_service()
        token = request.COOKIES.get("modora_session")
        if parsed is None:
            snapshot = service.read(token, workspace_id, source=source_address(request))
            return _success_response(snapshot)
        data, expected_etag, idempotency_key = parsed
        snapshot, replayed = service.upsert(
            token,
            workspace_id,
            data,
            expected_etag,
            source_address(request),
            request.modora_request_id,
            idempotency_key=idempotency_key,
        )
        return _success_response(snapshot, replayed=replayed)
    except Exception as error:  # noqa: BLE001
        return _map_application_error(request, error)
