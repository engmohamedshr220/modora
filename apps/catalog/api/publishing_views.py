from django.core.exceptions import RequestDataTooBig
from django.http import JsonResponse
from django.middleware.csrf import CsrfViewMiddleware
from django.views.decorators.csrf import csrf_exempt

from apps.catalog.api.transport import profile_problem, profile_scope
from apps.catalog.application.ports import (
    ProfileEntitlementRequired,
    ProfileNotFound,
    ProfileStateConflict,
    ProfileValidation,
    RateLimited,
    Unavailable,
)
from apps.catalog.bootstrap import publishing_service
from apps.identity.api.session_transport import permitted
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


def _map_publishing_error(request, error):
    if isinstance(error, AuthenticationRequired):
        return profile_problem(request, "authentication_required")
    if isinstance(error, ProfileNotFound):
        return profile_problem(request, "not_found")
    if isinstance(error, ProfileValidation):
        return profile_problem(request, "validation_error", fields=error.errors)
    if isinstance(error, ProfileEntitlementRequired):
        return profile_problem(request, "entitlement_required")
    if isinstance(error, ProfileStateConflict):
        return profile_problem(request, "invalid_state_transition")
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


def _reject_get_body(request):
    try:
        if int(request.META.get("CONTENT_LENGTH") or 0) or request.read(1):
            return profile_problem(request, "validation_error", fields=[("body", "invalid")])
    except (ValueError, RequestDataTooBig):
        return profile_problem(request, "validation_error", fields=[("body", "invalid")])
    return None


def _authenticate_bearer(request, *, required_scope):
    if (
        not secure_transport(request)
        or request.COOKIES.get("modora_session")
        or request.headers.get("Modora-Workspace") is not None
    ):
        return None, profile_problem(request, "permission_denied")

    match = BEARER.fullmatch(request.headers.get("Authorization", ""))
    if not match:
        return None, _bearer_unauthorized(request)

    try:
        credential = credential_authentication().authenticate_credential(
            match.group(1), source=source_address(request)
        )
    except CredentialAuthenticationRequired:
        return None, _bearer_unauthorized(request)
    except CredentialRateLimited as error:
        return None, profile_problem(request, "rate_limited", retry=error.retry_after)
    except CredentialUnavailable:
        return None, profile_problem(request, "service_unavailable")

    if required_scope not in credential.scopes:
        return None, profile_problem(request, "permission_denied")
    return credential, None


def _session_precheck(request, *, method):
    if request.method != method:
        return None, profile_problem(request, "method_not_allowed", allow=method)
    if method == "POST":
        csrf_rejected = CsrfViewMiddleware(lambda r: None).process_view(
            request, lambda r: None, (), {}
        )
        if csrf_rejected is not None:
            return None, csrf_rejected
    if not permitted(request):
        return None, profile_problem(request, "permission_denied")
    workspace_id, rejected = profile_scope(request)
    if rejected is not None:
        return None, rejected
    return workspace_id, None


@csrf_exempt
def profile_preview_endpoint(request):
    if request.method != "GET":
        return profile_problem(request, "method_not_allowed", allow="GET")

    is_bearer = request.headers.get("Authorization") is not None
    if is_bearer:
        credential, rejected = _authenticate_bearer(request, required_scope=READ_SCOPE)
        if rejected is not None:
            return rejected
        workspace_id = credential.workspace_id
    else:
        workspace_id, rejected = _session_precheck(request, method="GET")
        if rejected is not None:
            return rejected

    if request.GET:
        return profile_problem(request, "validation_error", fields=[("body", "invalid")])
    rejected = _reject_get_body(request)
    if rejected is not None:
        return rejected

    try:
        service = publishing_service()
        if is_bearer:
            offering = service.preview_by_credential(workspace_id)
        else:
            offering = service.preview(
                request.COOKIES.get("modora_session"),
                workspace_id,
                source=source_address(request),
            )
        return JsonResponse(offering)
    except Exception as error:  # noqa: BLE001
        return _map_publishing_error(request, error)


def _handle_state_action(request, *, publish: bool):
    if request.method != "POST":
        return profile_problem(request, "method_not_allowed", allow="POST")

    is_bearer = request.headers.get("Authorization") is not None
    if is_bearer:
        credential, rejected = _authenticate_bearer(request, required_scope=WRITE_SCOPE)
        if rejected is not None:
            return rejected
        workspace_id = credential.workspace_id
    else:
        workspace_id, rejected = _session_precheck(request, method="POST")
        if rejected is not None:
            return rejected

    if request.GET:
        return profile_problem(request, "validation_error", fields=[("body", "invalid")])

    idempotency_key = request.headers.get("Idempotency-Key")
    try:
        service = publishing_service()
        if is_bearer:
            fn = service.publish_by_credential if publish else service.unpublish_by_credential
            snapshot, replayed = fn(
                credential.credential_id,
                workspace_id,
                request.modora_request_id,
                idempotency_key=idempotency_key,
            )
        else:
            fn = service.publish if publish else service.unpublish
            snapshot, replayed = fn(
                request.COOKIES.get("modora_session"),
                workspace_id,
                source_address(request),
                request.modora_request_id,
                idempotency_key=idempotency_key,
            )
        response = JsonResponse(snapshot.body)
        response["ETag"] = snapshot.etag
        if replayed:
            response["Idempotent-Replayed"] = "true"
        return response
    except Exception as error:  # noqa: BLE001
        return _map_publishing_error(request, error)


@csrf_exempt
def profile_publish_endpoint(request):
    return _handle_state_action(request, publish=True)


@csrf_exempt
def profile_unpublish_endpoint(request):
    return _handle_state_action(request, publish=False)


def public_profile_endpoint(request, slug):
    if request.method != "GET":
        return profile_problem(request, "method_not_allowed", allow="GET")
    if request.GET:
        return profile_problem(request, "validation_error", fields=[("body", "invalid")])
    rejected = _reject_get_body(request)
    if rejected is not None:
        return rejected
    try:
        offering = publishing_service().public_profile(slug, source=source_address(request))
        return JsonResponse(offering)
    except Exception as error:  # noqa: BLE001
        return _map_publishing_error(request, error)
