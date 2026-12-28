"""Thin HTTP transport views for BookableResource (P7.01)."""

from django.core.exceptions import RequestDataTooBig
from django.http import JsonResponse
from django.middleware.csrf import CsrfViewMiddleware
from django.views.decorators.csrf import csrf_exempt

from apps.catalog.api.serializers import (
    build_resource_page_link,
    parse_resource_action_body,
    parse_resource_body,
    parse_resource_list_query,
)
from apps.catalog.api.transport import profile_scope, resource_problem
from apps.catalog.application.ports import (
    RateLimited,
    ResourceConflict,
    ResourceEntitlementRequired,
    ResourceNotFound,
    ResourcePreconditionRequired,
    ResourceStateConflict,
    ResourceValidation,
    StaleResource,
    Unavailable,
)
from apps.catalog.bootstrap import resource_service
from apps.identity.api.session_transport import permitted
from apps.identity.api.transport import source_address
from apps.identity.application.ports import AuthenticationRequired
from apps.integrations.api.credentials import BEARER, secure_transport
from apps.integrations.application.credential_types import (
    CredentialAuthenticationRequired,
    CredentialPermissionDenied,
    CredentialRateLimited,
    CredentialUnavailable,
)
from apps.integrations.application.idempotency import (
    IdempotencyInProgress,
    IdempotencyKeyInvalid,
    IdempotencyKeyReused,
)
from apps.integrations.bootstrap import credential_authentication
from modora.api.pagination import page_envelope

READ_SCOPE = "catalog:read"
WRITE_SCOPE = "catalog:write"


def _bearer_unauthorized(request):
    response = resource_problem(request, "authentication_required")
    response["WWW-Authenticate"] = "Bearer"
    return response


def _map_application_error(request, error):
    if isinstance(error, AuthenticationRequired):
        return resource_problem(request, "authentication_required")
    if isinstance(error, CredentialAuthenticationRequired):
        return _bearer_unauthorized(request)
    if isinstance(error, CredentialPermissionDenied):
        return resource_problem(request, "permission_denied")
    if isinstance(error, ResourceEntitlementRequired):
        return resource_problem(request, "entitlement_required")
    if isinstance(error, ResourceNotFound):
        return resource_problem(request, "not_found")
    if isinstance(error, ResourceValidation):
        return resource_problem(request, "validation_error", fields=error.errors)
    if isinstance(error, ResourceConflict):
        return resource_problem(request, "conflict")
    if isinstance(error, ResourceStateConflict):
        return resource_problem(request, "invalid_state_transition")
    if isinstance(error, ResourcePreconditionRequired):
        return resource_problem(request, "precondition_required")
    if isinstance(error, StaleResource):
        return resource_problem(request, "precondition_failed")
    if isinstance(error, IdempotencyKeyInvalid):
        return resource_problem(
            request, "validation_error", fields=[("idempotency_key", "invalid")]
        )
    if isinstance(error, IdempotencyKeyReused):
        return resource_problem(request, "idempotency_key_reused")
    if isinstance(error, IdempotencyInProgress):
        return resource_problem(request, "idempotency_in_progress", retry=1)
    if isinstance(error, RateLimited):
        return resource_problem(request, "rate_limited", retry=error.retry_after)
    if isinstance(error, Unavailable):
        return resource_problem(request, "service_unavailable", retry=error.retry_after)
    return resource_problem(request, "internal_error")


def _snapshot_response(snapshot, *, status=200, replayed=False):
    response = JsonResponse(snapshot.body, status=status)
    response["ETag"] = snapshot.etag
    if replayed:
        response["Idempotent-Replayed"] = "true"
    return response


def _reject_get_body(request):
    try:
        if int(request.META.get("CONTENT_LENGTH") or 0) or request.read(1):
            return resource_problem(request, "validation_error", fields=[("body", "invalid")])
    except (ValueError, RequestDataTooBig):
        return resource_problem(request, "validation_error", fields=[("body", "invalid")])
    return None


def _authenticate_bearer(request, *, required_scope):
    if (
        not secure_transport(request)
        or request.COOKIES.get("modora_session")
        or request.headers.get("Modora-Workspace") is not None
    ):
        return None, resource_problem(request, "permission_denied")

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
        return None, resource_problem(request, "rate_limited", retry=error.retry_after)
    except CredentialUnavailable:
        return None, resource_problem(request, "service_unavailable")

    if required_scope not in credential.scopes:
        return None, resource_problem(request, "permission_denied")
    return credential, None


def _session_precheck(request, *, allowed_methods):
    if request.method not in allowed_methods:
        return None, resource_problem(
            request, "method_not_allowed", allow=", ".join(allowed_methods)
        )
    if request.method in ("POST", "PATCH"):
        csrf_rejected = CsrfViewMiddleware(lambda r: None).process_view(
            request, lambda r: None, (), {}
        )
        if csrf_rejected is not None:
            return None, csrf_rejected
    if not permitted(request):
        return None, resource_problem(request, "permission_denied")
    workspace_id, rejected = profile_scope(request)
    if rejected is not None:
        return None, rejected
    return workspace_id, None


@csrf_exempt
def resources_collection_endpoint(request):
    if request.method not in ("GET", "POST"):
        return resource_problem(request, "method_not_allowed", allow="GET, POST")

    is_bearer = request.headers.get("Authorization") is not None
    if is_bearer:
        required_scope = READ_SCOPE if request.method == "GET" else WRITE_SCOPE
        credential, rejected = _authenticate_bearer(request, required_scope=required_scope)
        if rejected is not None:
            return rejected
        workspace_id = credential.workspace_id
    else:
        workspace_id, rejected = _session_precheck(request, allowed_methods=("GET", "POST"))
        if rejected is not None:
            return rejected

    if request.method == "GET":
        rejected = _reject_get_body(request)
        if rejected is not None:
            return rejected
        query, rejected = parse_resource_list_query(request)
        if rejected is not None:
            return rejected
        limit, cursor, filters = query
        try:
            service = resource_service()
            if is_bearer:
                page = service.list_by_credential(
                    workspace_id, limit=limit, cursor=cursor, filters=filters
                )
            else:
                page = service.list(
                    request.COOKIES.get("modora_session"),
                    workspace_id,
                    source=source_address(request),
                    limit=limit,
                    cursor=cursor,
                    filters=filters,
                )
            return JsonResponse(
                page_envelope(
                    page.results,
                    build_resource_page_link(request, limit, page.next, filters),
                    build_resource_page_link(request, limit, page.previous, filters),
                )
            )
        except Exception as error:  # noqa: BLE001
            return _map_application_error(request, error)

    if request.GET:
        return resource_problem(request, "validation_error", fields=[("body", "invalid")])
    parsed, rejected = parse_resource_body(request)
    if rejected is not None:
        return rejected
    data, _, idempotency_key = parsed
    try:
        service = resource_service()
        if is_bearer:
            snapshot, replayed = service.create_by_credential(
                credential.credential_id,
                workspace_id,
                data,
                request.modora_request_id,
                idempotency_key=idempotency_key,
            )
        else:
            snapshot, replayed = service.create(
                request.COOKIES.get("modora_session"),
                workspace_id,
                data,
                source_address(request),
                request.modora_request_id,
                idempotency_key=idempotency_key,
            )
        return _snapshot_response(snapshot, status=201, replayed=replayed)
    except Exception as error:  # noqa: BLE001
        return _map_application_error(request, error)


@csrf_exempt
def resource_detail_endpoint(request, resource_id):
    if request.method not in ("GET", "PATCH"):
        return resource_problem(request, "method_not_allowed", allow="GET, PATCH")

    is_bearer = request.headers.get("Authorization") is not None
    if is_bearer:
        required_scope = READ_SCOPE if request.method == "GET" else WRITE_SCOPE
        credential, rejected = _authenticate_bearer(request, required_scope=required_scope)
        if rejected is not None:
            return rejected
        workspace_id = credential.workspace_id
    else:
        workspace_id, rejected = _session_precheck(request, allowed_methods=("GET", "PATCH"))
        if rejected is not None:
            return rejected

    if request.GET:
        return resource_problem(request, "validation_error", fields=[("body", "invalid")])

    if request.method == "GET":
        rejected = _reject_get_body(request)
        if rejected is not None:
            return rejected
        try:
            service = resource_service()
            if is_bearer:
                snapshot = service.read_by_credential(workspace_id, resource_id)
            else:
                snapshot = service.read(
                    request.COOKIES.get("modora_session"),
                    workspace_id,
                    resource_id,
                    source_address(request),
                )
            return _snapshot_response(snapshot)
        except Exception as error:  # noqa: BLE001
            return _map_application_error(request, error)

    parsed, rejected = parse_resource_body(request)
    if rejected is not None:
        return rejected
    data, if_match, idempotency_key = parsed
    try:
        service = resource_service()
        if is_bearer:
            snapshot, replayed = service.update_by_credential(
                credential.credential_id,
                workspace_id,
                resource_id,
                data,
                if_match,
                request.modora_request_id,
                idempotency_key=idempotency_key,
            )
        else:
            snapshot, replayed = service.update(
                request.COOKIES.get("modora_session"),
                workspace_id,
                resource_id,
                data,
                if_match,
                source_address(request),
                request.modora_request_id,
                idempotency_key=idempotency_key,
            )
        return _snapshot_response(snapshot, status=200, replayed=replayed)
    except Exception as error:  # noqa: BLE001
        return _map_application_error(request, error)


def _resource_action_endpoint(request, resource_id, action: str):
    if request.method != "POST":
        return resource_problem(request, "method_not_allowed", allow="POST")

    is_bearer = request.headers.get("Authorization") is not None
    if is_bearer:
        credential, rejected = _authenticate_bearer(request, required_scope=WRITE_SCOPE)
        if rejected is not None:
            return rejected
        workspace_id = credential.workspace_id
    else:
        workspace_id, rejected = _session_precheck(request, allowed_methods=("POST",))
        if rejected is not None:
            return rejected

    if request.GET:
        return resource_problem(request, "validation_error", fields=[("body", "invalid")])

    parsed, rejected = parse_resource_action_body(request)
    if rejected is not None:
        return rejected
    if_match, idempotency_key = parsed
    try:
        service = resource_service()
        if is_bearer:
            snapshot, replayed = service.transition_by_credential(
                credential.credential_id,
                workspace_id,
                resource_id,
                action,
                request.modora_request_id,
                expected_etag=if_match,
                idempotency_key=idempotency_key,
            )
        else:
            snapshot, replayed = service.transition(
                request.COOKIES.get("modora_session"),
                workspace_id,
                resource_id,
                action,
                source_address(request),
                request.modora_request_id,
                expected_etag=if_match,
                idempotency_key=idempotency_key,
            )
        return _snapshot_response(snapshot, status=200, replayed=replayed)
    except Exception as error:  # noqa: BLE001
        return _map_application_error(request, error)


@csrf_exempt
def resource_activate_endpoint(request, resource_id):
    return _resource_action_endpoint(request, resource_id, "activate")


@csrf_exempt
def resource_deactivate_endpoint(request, resource_id):
    return _resource_action_endpoint(request, resource_id, "deactivate")


@csrf_exempt
def resource_archive_endpoint(request, resource_id):
    return _resource_action_endpoint(request, resource_id, "archive")
