from django.core.exceptions import RequestDataTooBig
from django.http import HttpResponse, JsonResponse
from django.middleware.csrf import CsrfViewMiddleware
from django.views.decorators.csrf import csrf_exempt

from apps.catalog.api.serializers import (
    build_assignment_page_link,
    build_department_assignment_page_link,
    build_provider_page_link,
    parse_assignment_body,
    parse_assignment_list_query,
    parse_department_assignment_body,
    parse_department_assignment_list_query,
    parse_provider_body,
    parse_provider_list_query,
)
from apps.catalog.api.transport import assignment_problem, profile_scope, provider_problem
from apps.catalog.application.ports import (
    ProviderConflict,
    ProviderNotFound,
    ProviderPreconditionRequired,
    ProviderValidation,
    RateLimited,
    StaleProvider,
    Unavailable,
)
from apps.catalog.bootstrap import provider_service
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

READ_SCOPE = "catalog:read"
WRITE_SCOPE = "catalog:write"


def _bearer_unauthorized(request, problem_fn):
    response = problem_fn(request, "authentication_required")
    response["WWW-Authenticate"] = "Bearer"
    return response


def _map_application_error(request, error, problem_fn):
    if isinstance(error, AuthenticationRequired):
        return problem_fn(request, "authentication_required")
    if isinstance(error, ProviderNotFound):
        return problem_fn(request, "not_found")
    if isinstance(error, ProviderValidation):
        return problem_fn(request, "validation_error", fields=error.errors)
    if isinstance(error, ProviderConflict):
        return problem_fn(request, "conflict")
    if isinstance(error, ProviderPreconditionRequired):
        return problem_fn(request, "precondition_required")
    if isinstance(error, StaleProvider):
        return problem_fn(request, "precondition_failed")
    if isinstance(error, IdempotencyKeyInvalid):
        return problem_fn(request, "validation_error", fields=[("idempotency_key", "invalid")])
    if isinstance(error, IdempotencyKeyReused):
        return problem_fn(request, "idempotency_key_reused")
    if isinstance(error, IdempotencyInProgress):
        return problem_fn(request, "idempotency_in_progress", retry=1)
    if isinstance(error, RateLimited):
        return problem_fn(request, "rate_limited", retry=error.retry_after)
    if isinstance(error, Unavailable):
        return problem_fn(request, "service_unavailable", retry=error.retry_after)
    return problem_fn(request, "internal_error")


def _snapshot_response(snapshot, *, status=200, replayed=False):
    response = JsonResponse(snapshot.body, status=status)
    response["ETag"] = snapshot.etag
    if replayed:
        response["Idempotent-Replayed"] = "true"
    return response


def _reject_empty_body_expected(request, problem_fn):
    try:
        if int(request.META.get("CONTENT_LENGTH") or 0) or request.read(1):
            return problem_fn(request, "validation_error", fields=[("body", "invalid")])
    except (ValueError, RequestDataTooBig):
        return problem_fn(request, "validation_error", fields=[("body", "invalid")])
    return None


def _authenticate_bearer(request, *, required_scope, problem_fn):
    if (
        not secure_transport(request)
        or request.COOKIES.get("modora_session")
        or request.headers.get("Modora-Workspace") is not None
    ):
        return None, problem_fn(request, "permission_denied")

    match = BEARER.fullmatch(request.headers.get("Authorization", ""))
    if not match:
        return None, _bearer_unauthorized(request, problem_fn)

    try:
        credential = credential_authentication().authenticate_credential(
            match.group(1), source=source_address(request)
        )
    except CredentialAuthenticationRequired:
        return None, _bearer_unauthorized(request, problem_fn)
    except CredentialRateLimited as error:
        return None, problem_fn(request, "rate_limited", retry=error.retry_after)
    except CredentialUnavailable:
        return None, problem_fn(request, "service_unavailable")

    if required_scope not in credential.scopes:
        return None, problem_fn(request, "permission_denied")
    return credential, None


def _session_precheck(request, *, allowed_methods, problem_fn):
    if request.method not in allowed_methods:
        return None, problem_fn(request, "method_not_allowed", allow=", ".join(allowed_methods))
    if request.method in ("POST", "PATCH", "DELETE"):
        csrf_rejected = CsrfViewMiddleware(lambda r: None).process_view(
            request, lambda r: None, (), {}
        )
        if csrf_rejected is not None:
            return None, csrf_rejected
    if not permitted(request):
        return None, problem_fn(request, "permission_denied")
    workspace_id, rejected = profile_scope(request)
    if rejected is not None:
        return None, rejected
    return workspace_id, None


@csrf_exempt
def providers_collection_endpoint(request):
    if request.method not in ("GET", "POST"):
        return provider_problem(request, "method_not_allowed", allow="GET, POST")

    is_bearer = request.headers.get("Authorization") is not None
    if is_bearer:
        required_scope = READ_SCOPE if request.method == "GET" else WRITE_SCOPE
        credential, rejected = _authenticate_bearer(
            request, required_scope=required_scope, problem_fn=provider_problem
        )
        if rejected is not None:
            return rejected
        workspace_id = credential.workspace_id
    else:
        workspace_id, rejected = _session_precheck(
            request, allowed_methods=("GET", "POST"), problem_fn=provider_problem
        )
        if rejected is not None:
            return rejected

    if request.method == "GET":
        rejected = _reject_empty_body_expected(request, provider_problem)
        if rejected is not None:
            return rejected
        query, rejected = parse_provider_list_query(request)
        if rejected is not None:
            return rejected
        limit, cursor, filters = query
        try:
            service = provider_service()
            if is_bearer:
                page = service.list_providers_by_credential(
                    workspace_id, limit=limit, cursor=cursor, filters=filters
                )
            else:
                page = service.list_providers(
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
                    build_provider_page_link(request, limit, page.next, filters),
                    build_provider_page_link(request, limit, page.previous, filters),
                )
            )
        except Exception as error:  # noqa: BLE001
            return _map_application_error(request, error, provider_problem)

    if request.GET:
        return provider_problem(request, "validation_error", fields=[("body", "invalid")])
    parsed, rejected = parse_provider_body(request)
    if rejected is not None:
        return rejected
    data, _, idempotency_key = parsed
    try:
        service = provider_service()
        if is_bearer:
            snapshot, replayed = service.create_provider_by_credential(
                credential.credential_id,
                workspace_id,
                data,
                request.modora_request_id,
                idempotency_key=idempotency_key,
            )
        else:
            snapshot, replayed = service.create_provider(
                request.COOKIES.get("modora_session"),
                workspace_id,
                data,
                source_address(request),
                request.modora_request_id,
                idempotency_key=idempotency_key,
            )
        return _snapshot_response(snapshot, status=200 if replayed else 201, replayed=replayed)
    except Exception as error:  # noqa: BLE001
        return _map_application_error(request, error, provider_problem)


@csrf_exempt
def provider_detail_endpoint(request, provider_id):
    if request.method not in ("GET", "PATCH"):
        return provider_problem(request, "method_not_allowed", allow="GET, PATCH")

    is_bearer = request.headers.get("Authorization") is not None
    if is_bearer:
        required_scope = READ_SCOPE if request.method == "GET" else WRITE_SCOPE
        credential, rejected = _authenticate_bearer(
            request, required_scope=required_scope, problem_fn=provider_problem
        )
        if rejected is not None:
            return rejected
        workspace_id = credential.workspace_id
    else:
        workspace_id, rejected = _session_precheck(
            request, allowed_methods=("GET", "PATCH"), problem_fn=provider_problem
        )
        if rejected is not None:
            return rejected

    if request.GET:
        return provider_problem(request, "validation_error", fields=[("body", "invalid")])

    if request.method == "GET":
        rejected = _reject_empty_body_expected(request, provider_problem)
        if rejected is not None:
            return rejected
        try:
            service = provider_service()
            if is_bearer:
                snapshot = service.read_provider_by_credential(workspace_id, provider_id)
            else:
                snapshot = service.read_provider(
                    request.COOKIES.get("modora_session"),
                    workspace_id,
                    provider_id,
                    source=source_address(request),
                )
            return _snapshot_response(snapshot)
        except Exception as error:  # noqa: BLE001
            return _map_application_error(request, error, provider_problem)

    parsed, rejected = parse_provider_body(request)
    if rejected is not None:
        return rejected
    data, expected_etag, idempotency_key = parsed
    try:
        service = provider_service()
        if is_bearer:
            snapshot, replayed = service.update_provider_by_credential(
                credential.credential_id,
                workspace_id,
                provider_id,
                data,
                expected_etag,
                request.modora_request_id,
                idempotency_key=idempotency_key,
            )
        else:
            snapshot, replayed = service.update_provider(
                request.COOKIES.get("modora_session"),
                workspace_id,
                provider_id,
                data,
                expected_etag,
                source_address(request),
                request.modora_request_id,
                idempotency_key=idempotency_key,
            )
        return _snapshot_response(snapshot, replayed=replayed)
    except Exception as error:  # noqa: BLE001
        return _map_application_error(request, error, provider_problem)


@csrf_exempt
def provider_assignments_collection_endpoint(request):
    if request.method not in ("GET", "POST"):
        return assignment_problem(request, "method_not_allowed", allow="GET, POST")

    is_bearer = request.headers.get("Authorization") is not None
    if is_bearer:
        required_scope = READ_SCOPE if request.method == "GET" else WRITE_SCOPE
        credential, rejected = _authenticate_bearer(
            request, required_scope=required_scope, problem_fn=assignment_problem
        )
        if rejected is not None:
            return rejected
        workspace_id = credential.workspace_id
    else:
        workspace_id, rejected = _session_precheck(
            request, allowed_methods=("GET", "POST"), problem_fn=assignment_problem
        )
        if rejected is not None:
            return rejected

    if request.method == "GET":
        rejected = _reject_empty_body_expected(request, assignment_problem)
        if rejected is not None:
            return rejected
        query, rejected = parse_assignment_list_query(request)
        if rejected is not None:
            return rejected
        limit, cursor, filters = query
        try:
            service = provider_service()
            if is_bearer:
                page = service.list_assignments_by_credential(
                    workspace_id, limit=limit, cursor=cursor, filters=filters
                )
            else:
                page = service.list_assignments(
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
                    build_assignment_page_link(request, limit, page.next, filters),
                    build_assignment_page_link(request, limit, page.previous, filters),
                )
            )
        except Exception as error:  # noqa: BLE001
            return _map_application_error(request, error, assignment_problem)

    if request.GET:
        return assignment_problem(request, "validation_error", fields=[("body", "invalid")])
    parsed, rejected = parse_assignment_body(request)
    if rejected is not None:
        return rejected
    data, idempotency_key = parsed
    try:
        service = provider_service()
        if is_bearer:
            body, replayed = service.create_assignment_by_credential(
                credential.credential_id,
                workspace_id,
                data,
                request.modora_request_id,
                idempotency_key=idempotency_key,
            )
        else:
            body, replayed = service.create_assignment(
                request.COOKIES.get("modora_session"),
                workspace_id,
                data,
                source_address(request),
                request.modora_request_id,
                idempotency_key=idempotency_key,
            )
        response = JsonResponse(body, status=200 if replayed else 201)
        if replayed:
            response["Idempotent-Replayed"] = "true"
        return response
    except Exception as error:  # noqa: BLE001
        return _map_application_error(request, error, assignment_problem)


@csrf_exempt
def provider_assignment_detail_endpoint(request, assignment_id):
    if request.method != "DELETE":
        return assignment_problem(request, "method_not_allowed", allow="DELETE")

    is_bearer = request.headers.get("Authorization") is not None
    if is_bearer:
        credential, rejected = _authenticate_bearer(
            request, required_scope=WRITE_SCOPE, problem_fn=assignment_problem
        )
        if rejected is not None:
            return rejected
        workspace_id = credential.workspace_id
    else:
        workspace_id, rejected = _session_precheck(
            request, allowed_methods=("DELETE",), problem_fn=assignment_problem
        )
        if rejected is not None:
            return rejected

    if request.GET:
        return assignment_problem(request, "validation_error", fields=[("body", "invalid")])
    rejected = _reject_empty_body_expected(request, assignment_problem)
    if rejected is not None:
        return rejected

    try:
        service = provider_service()
        if is_bearer:
            service.delete_assignment_by_credential(
                credential.credential_id,
                workspace_id,
                assignment_id,
                request.modora_request_id,
            )
        else:
            service.delete_assignment(
                request.COOKIES.get("modora_session"),
                workspace_id,
                assignment_id,
                source_address(request),
                request.modora_request_id,
            )
        return HttpResponse(status=204)
    except Exception as error:  # noqa: BLE001
        return _map_application_error(request, error, assignment_problem)


@csrf_exempt
def department_provider_assignments_collection_endpoint(request):
    if request.method not in ("GET", "POST"):
        return assignment_problem(request, "method_not_allowed", allow="GET, POST")

    is_bearer = request.headers.get("Authorization") is not None
    if is_bearer:
        required_scope = READ_SCOPE if request.method == "GET" else WRITE_SCOPE
        credential, rejected = _authenticate_bearer(
            request, required_scope=required_scope, problem_fn=assignment_problem
        )
        if rejected is not None:
            return rejected
        workspace_id = credential.workspace_id
    else:
        workspace_id, rejected = _session_precheck(
            request, allowed_methods=("GET", "POST"), problem_fn=assignment_problem
        )
        if rejected is not None:
            return rejected

    if request.method == "GET":
        rejected = _reject_empty_body_expected(request, assignment_problem)
        if rejected is not None:
            return rejected
        query, rejected = parse_department_assignment_list_query(request)
        if rejected is not None:
            return rejected
        limit, cursor, filters = query
        try:
            service = provider_service()
            if is_bearer:
                page = service.list_department_assignments_by_credential(
                    workspace_id, limit=limit, cursor=cursor, filters=filters
                )
            else:
                page = service.list_department_assignments(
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
                    build_department_assignment_page_link(request, limit, page.next, filters),
                    build_department_assignment_page_link(request, limit, page.previous, filters),
                )
            )
        except Exception as error:  # noqa: BLE001
            return _map_application_error(request, error, assignment_problem)

    if request.GET:
        return assignment_problem(request, "validation_error", fields=[("body", "invalid")])
    parsed, rejected = parse_department_assignment_body(request)
    if rejected is not None:
        return rejected
    data, _, idempotency_key = parsed
    try:
        service = provider_service()
        if is_bearer:
            snapshot, replayed = service.create_department_assignment_by_credential(
                credential.credential_id,
                workspace_id,
                data,
                request.modora_request_id,
                idempotency_key=idempotency_key,
            )
        else:
            snapshot, replayed = service.create_department_assignment(
                request.COOKIES.get("modora_session"),
                workspace_id,
                data,
                source_address(request),
                request.modora_request_id,
                idempotency_key=idempotency_key,
            )
        return _snapshot_response(snapshot, status=201, replayed=replayed)
    except Exception as error:  # noqa: BLE001
        return _map_application_error(request, error, assignment_problem)


@csrf_exempt
def department_provider_assignment_detail_endpoint(request, assignment_id):
    if request.method not in ("PATCH", "DELETE"):
        return assignment_problem(request, "method_not_allowed", allow="PATCH, DELETE")

    is_bearer = request.headers.get("Authorization") is not None
    if is_bearer:
        credential, rejected = _authenticate_bearer(
            request, required_scope=WRITE_SCOPE, problem_fn=assignment_problem
        )
        if rejected is not None:
            return rejected
        workspace_id = credential.workspace_id
    else:
        workspace_id, rejected = _session_precheck(
            request, allowed_methods=("PATCH", "DELETE"), problem_fn=assignment_problem
        )
        if rejected is not None:
            return rejected

    if request.GET:
        return assignment_problem(request, "validation_error", fields=[("body", "invalid")])

    if request.method == "PATCH":
        parsed, rejected = parse_department_assignment_body(request)
        if rejected is not None:
            return rejected
        data, expected_etag, idempotency_key = parsed
        try:
            service = provider_service()
            if is_bearer:
                snapshot, replayed = service.update_department_assignment_by_credential(
                    credential.credential_id,
                    workspace_id,
                    assignment_id,
                    data,
                    expected_etag,
                    request.modora_request_id,
                    idempotency_key=idempotency_key,
                )
            else:
                snapshot, replayed = service.update_department_assignment(
                    request.COOKIES.get("modora_session"),
                    workspace_id,
                    assignment_id,
                    data,
                    expected_etag,
                    source_address(request),
                    request.modora_request_id,
                    idempotency_key=idempotency_key,
                )
            return _snapshot_response(snapshot, replayed=replayed)
        except Exception as error:  # noqa: BLE001
            return _map_application_error(request, error, assignment_problem)

    rejected = _reject_empty_body_expected(request, assignment_problem)
    if rejected is not None:
        return rejected
    try:
        service = provider_service()
        if is_bearer:
            service.delete_department_assignment_by_credential(
                credential.credential_id,
                workspace_id,
                assignment_id,
                request.modora_request_id,
            )
        else:
            service.delete_department_assignment(
                request.COOKIES.get("modora_session"),
                workspace_id,
                assignment_id,
                source_address(request),
                request.modora_request_id,
            )
        return HttpResponse(status=204)
    except Exception as error:  # noqa: BLE001
        return _map_application_error(request, error, assignment_problem)
