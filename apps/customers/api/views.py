from django.core.exceptions import RequestDataTooBig
from django.http import JsonResponse
from django.middleware.csrf import CsrfViewMiddleware
from django.views.decorators.csrf import csrf_exempt

from apps.customers.api.serializers import (
    build_customer_page_link,
    parse_customer_json_body,
    parse_customer_list_query,
)
from apps.customers.api.transport import customer_problem, customer_scope
from apps.customers.application.ports import (
    CustomerConflict,
    CustomerNotFound,
    CustomerPreconditionRequired,
    CustomerValidation,
    RateLimited,
    StaleCustomer,
    Unavailable,
)
from apps.customers.bootstrap import customer_service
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
from modora.api.pagination import page_envelope

READ_SCOPE = "customers:read"
WRITE_SCOPE = "customers:write"


def _bearer_unauthorized(request):
    response = customer_problem(request, "authentication_required")
    response["WWW-Authenticate"] = "Bearer"
    return response


def _map_application_error(request, error):
    if isinstance(error, AuthenticationRequired):
        return customer_problem(request, "authentication_required")
    if isinstance(error, CustomerNotFound):
        return customer_problem(request, "not_found")
    if isinstance(error, CustomerValidation):
        return customer_problem(request, "validation_error", fields=error.errors)
    if isinstance(error, CustomerConflict):
        return customer_problem(request, "conflict")
    if isinstance(error, CustomerPreconditionRequired):
        return customer_problem(request, "precondition_required")
    if isinstance(error, StaleCustomer):
        return customer_problem(request, "precondition_failed")
    if isinstance(error, IdempotencyKeyInvalid):
        return customer_problem(
            request, "validation_error", fields=[("idempotency_key", "invalid")]
        )
    if isinstance(error, IdempotencyKeyReused):
        return customer_problem(request, "idempotency_key_reused")
    if isinstance(error, IdempotencyInProgress):
        return customer_problem(request, "idempotency_in_progress", retry=1)
    if isinstance(error, RateLimited):
        return customer_problem(request, "rate_limited", retry=error.retry_after)
    if isinstance(error, Unavailable):
        return customer_problem(request, "service_unavailable", retry=error.retry_after)
    return customer_problem(request, "internal_error")


def _snapshot_response(snapshot, *, status=200, replayed=False):
    response = JsonResponse(snapshot.body, status=status)
    response["ETag"] = snapshot.etag
    if replayed:
        response["Idempotent-Replayed"] = "true"
    return response


def _reject_get_body(request):
    try:
        if int(request.META.get("CONTENT_LENGTH") or 0) or request.read(1):
            return customer_problem(request, "validation_error", fields=[("body", "invalid")])
    except (ValueError, RequestDataTooBig):
        return customer_problem(request, "validation_error", fields=[("body", "invalid")])
    return None


def _authenticate_bearer(request, *, required_scope):
    if (
        not secure_transport(request)
        or request.COOKIES.get("modora_session")
        or request.headers.get("Modora-Workspace") is not None
    ):
        return None, customer_problem(request, "permission_denied")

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
        return None, customer_problem(request, "rate_limited", retry=error.retry_after)
    except CredentialUnavailable:
        return None, customer_problem(request, "service_unavailable")

    if required_scope not in credential.scopes:
        return None, customer_problem(request, "permission_denied")
    return credential, None


def _session_precheck(request, *, allowed_methods):
    if request.method not in allowed_methods:
        return None, customer_problem(
            request, "method_not_allowed", allow=", ".join(allowed_methods)
        )
    if request.method in ("POST", "PATCH"):
        csrf_rejected = CsrfViewMiddleware(lambda r: None).process_view(
            request, lambda r: None, (), {}
        )
        if csrf_rejected is not None:
            return None, csrf_rejected
    if not permitted(request):
        return None, customer_problem(request, "permission_denied")
    workspace_id, rejected = customer_scope(request)
    if rejected is not None:
        return None, rejected
    return workspace_id, None


@csrf_exempt
def customer_policy_endpoint(request):
    if request.method not in ("GET", "PATCH"):
        return customer_problem(request, "method_not_allowed", allow="GET, PATCH")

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
        return customer_problem(request, "validation_error", fields=[("body", "invalid")])

    if request.method == "GET":
        rejected = _reject_get_body(request)
        if rejected is not None:
            return rejected
        try:
            service = customer_service()
            if is_bearer:
                snapshot = service.read_policy_by_credential(workspace_id)
            else:
                snapshot = service.read_policy(
                    request.COOKIES.get("modora_session"),
                    workspace_id,
                    source=source_address(request),
                )
            return _snapshot_response(snapshot)
        except Exception as error:  # noqa: BLE001
            return _map_application_error(request, error)

    parsed, rejected = parse_customer_json_body(request)
    if rejected is not None:
        return rejected
    data, expected_etag, idempotency_key = parsed
    try:
        service = customer_service()
        if is_bearer:
            snapshot, replayed = service.update_policy_by_credential(
                credential.credential_id,
                workspace_id,
                data,
                expected_etag,
                request.modora_request_id,
                idempotency_key=idempotency_key,
            )
        else:
            snapshot, replayed = service.update_policy(
                request.COOKIES.get("modora_session"),
                workspace_id,
                data,
                expected_etag,
                source_address(request),
                request.modora_request_id,
                idempotency_key=idempotency_key,
            )
        return _snapshot_response(snapshot, replayed=replayed)
    except Exception as error:  # noqa: BLE001
        return _map_application_error(request, error)


@csrf_exempt
def customers_collection_endpoint(request):
    if request.method not in ("GET", "POST"):
        return customer_problem(request, "method_not_allowed", allow="GET, POST")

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
        query, rejected = parse_customer_list_query(request)
        if rejected is not None:
            return rejected
        limit, cursor, filters = query
        try:
            service = customer_service()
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
                    build_customer_page_link(request, limit, page.next, filters),
                    build_customer_page_link(request, limit, page.previous, filters),
                )
            )
        except Exception as error:  # noqa: BLE001
            return _map_application_error(request, error)

    if request.GET:
        return customer_problem(request, "validation_error", fields=[("body", "invalid")])
    parsed, rejected = parse_customer_json_body(request)
    if rejected is not None:
        return rejected
    data, _, idempotency_key = parsed
    try:
        service = customer_service()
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
        return _snapshot_response(snapshot, status=200 if replayed else 201, replayed=replayed)
    except Exception as error:  # noqa: BLE001
        return _map_application_error(request, error)


@csrf_exempt
def customer_detail_endpoint(request, customer_id):
    if request.method not in ("GET", "PATCH"):
        return customer_problem(request, "method_not_allowed", allow="GET, PATCH")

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
        return customer_problem(request, "validation_error", fields=[("body", "invalid")])

    if request.method == "GET":
        rejected = _reject_get_body(request)
        if rejected is not None:
            return rejected
        try:
            service = customer_service()
            if is_bearer:
                snapshot = service.read_by_credential(workspace_id, customer_id)
            else:
                snapshot = service.read(
                    request.COOKIES.get("modora_session"),
                    workspace_id,
                    customer_id,
                    source=source_address(request),
                )
            return _snapshot_response(snapshot)
        except Exception as error:  # noqa: BLE001
            return _map_application_error(request, error)

    parsed, rejected = parse_customer_json_body(request)
    if rejected is not None:
        return rejected
    data, expected_etag, idempotency_key = parsed
    try:
        service = customer_service()
        if is_bearer:
            snapshot, replayed = service.update_by_credential(
                credential.credential_id,
                workspace_id,
                customer_id,
                data,
                expected_etag,
                request.modora_request_id,
                idempotency_key=idempotency_key,
            )
        else:
            snapshot, replayed = service.update(
                request.COOKIES.get("modora_session"),
                workspace_id,
                customer_id,
                data,
                expected_etag,
                source_address(request),
                request.modora_request_id,
                idempotency_key=idempotency_key,
            )
        return _snapshot_response(snapshot, replayed=replayed)
    except Exception as error:  # noqa: BLE001
        return _map_application_error(request, error)
