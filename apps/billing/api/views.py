from uuid import UUID

from django.core.exceptions import RequestDataTooBig
from django.http import JsonResponse
from django.middleware.csrf import CsrfViewMiddleware
from django.views.decorators.csrf import csrf_exempt

from apps.billing.api.errors import billing_problem
from apps.billing.api.serializers import build_page_link, parse_json_body, parse_list_query
from apps.billing.application.ports import BillingCredentialActor, BillingSessionActor
from apps.billing.bootstrap import billing_service
from apps.identity.api.session_transport import permitted
from apps.identity.api.transport import source_address
from apps.integrations.api.credentials import BEARER, secure_transport
from apps.integrations.bootstrap import credential_authentication
from modora.api.pagination import page_envelope

READ_SCOPE = "billing:read"
WRITE_SCOPE = "billing:write"


def _bearer_unauthorized(request):
    response = billing_problem(request, "authentication_required")
    response["WWW-Authenticate"] = "Bearer"
    return response


def _map_error(request, error):
    name = type(error).__name__
    if name in ("AuthenticationRequired", "CredentialAuthenticationRequired"):
        return _bearer_unauthorized(request)
    if name == "BillingRecordNotFound":
        return billing_problem(request, "not_found")
    if name in ("BillingPermissionDenied", "CredentialPermissionDenied"):
        return billing_problem(request, "permission_denied")
    if name == "BillingEntitlementRequired":
        return billing_problem(request, "entitlement_required")
    if name == "InvalidBillingInput":
        return billing_problem(request, "validation_error", fields=error.errors)
    if name == "InvalidBillingTransition":
        return billing_problem(request, "invalid_state_transition")
    if name == "BillingPreconditionRequired":
        return billing_problem(request, "precondition_required")
    if name == "StaleBillingVersion":
        return billing_problem(request, "stale_version")
    if name == "IdempotencyKeyInvalid":
        return billing_problem(request, "validation_error", fields=[("idempotency_key", "invalid")])
    if name == "IdempotencyKeyReused":
        return billing_problem(request, "idempotency_key_reused")
    if name == "IdempotencyInProgress":
        return billing_problem(request, "idempotency_in_progress", retry=1)
    if name in ("BillingRateLimited", "CredentialRateLimited"):
        return billing_problem(request, "rate_limited", retry=error.retry_after)
    if name in ("BillingUnavailable", "CredentialUnavailable", "DependencyUnavailable"):
        return billing_problem(
            request, "service_unavailable", retry=getattr(error, "retry_after", None)
        )
    return billing_problem(request, "internal_error")


def _session_scope(request):
    raw = request.headers.get("Modora-Workspace")
    if raw is None:
        return None, billing_problem(
            request, "validation_error", fields=[("modora_workspace", "required")]
        )
    try:
        workspace_id = UUID(raw)
        if str(workspace_id) != raw:
            raise ValueError
    except (ValueError, TypeError):
        return None, billing_problem(
            request, "validation_error", fields=[("modora_workspace", "invalid")]
        )
    return workspace_id, None


def _reject_body(request):
    try:
        if int(request.META.get("CONTENT_LENGTH") or 0) or request.read(1):
            return billing_problem(request, "validation_error", fields=[("body", "invalid")])
    except (ValueError, RequestDataTooBig):
        return billing_problem(request, "validation_error", fields=[("body", "invalid")])
    return None


def _authenticate(request, *, write: bool):
    if request.headers.get("Authorization") is not None:
        if (
            not secure_transport(request)
            or request.COOKIES.get("modora_session")
            or request.headers.get("Modora-Workspace") is not None
        ):
            return None, None, billing_problem(request, "permission_denied")
        match = BEARER.fullmatch(request.headers.get("Authorization", ""))
        if not match:
            return None, None, _bearer_unauthorized(request)
        source = source_address(request)
        try:
            principal = credential_authentication().authenticate_credential(
                match.group(1), source=source
            )
        except Exception as error:  # noqa: BLE001
            return None, None, _map_error(request, error)
        required = WRITE_SCOPE if write else READ_SCOPE
        if required not in principal.scopes:
            return None, None, billing_problem(request, "permission_denied")
        actor = BillingCredentialActor(principal.credential_id, principal.workspace_id, source)
        return actor, principal.workspace_id, None

    if not permitted(request):
        return None, None, billing_problem(request, "permission_denied")
    if write:
        denied = CsrfViewMiddleware(lambda req: None).process_view(
            request, lambda req: None, (), {}
        )
        if denied is not None:
            return None, None, denied
    workspace_id, rejected = _session_scope(request)
    if rejected is not None:
        return None, None, rejected
    actor = BillingSessionActor(request.COOKIES.get("modora_session", ""), source_address(request))
    return actor, workspace_id, None


def _snapshot_response(snapshot, *, status=200, replayed=False):
    response = JsonResponse(snapshot.body, status=status)
    response["ETag"] = snapshot.etag
    if replayed:
        response["Idempotent-Replayed"] = "true"
    return response


@csrf_exempt
def billing_records_collection_endpoint(request):
    if request.method not in ("GET", "POST"):
        return billing_problem(request, "method_not_allowed", allow="GET, POST")
    write = request.method == "POST"
    actor, workspace_id, rejected = _authenticate(request, write=write)
    if rejected is not None:
        return rejected
    if request.method == "GET":
        rejected = _reject_body(request)
        if rejected is not None:
            return rejected
        parsed, rejected = parse_list_query(request)
        if rejected is not None:
            return rejected
        limit, cursor, filters = parsed
        try:
            page = billing_service().list_records(
                actor, workspace_id, limit=limit, cursor=cursor, filters=filters
            )
            return JsonResponse(
                page_envelope(
                    page.results,
                    build_page_link(
                        request, "/v1/billing_records", limit, page.next_cursor, filters
                    ),
                    build_page_link(
                        request, "/v1/billing_records", limit, page.previous_cursor, filters
                    ),
                )
            )
        except Exception as error:  # noqa: BLE001
            return _map_error(request, error)

    if request.GET:
        return billing_problem(request, "validation_error", fields=[("query", "invalid")])
    data, rejected = parse_json_body(request)
    if rejected is not None:
        return rejected
    try:
        snapshot, replayed = billing_service().create_record(
            actor,
            workspace_id,
            data,
            idempotency_key=request.headers.get("Idempotency-Key"),
            request_id=request.modora_request_id,
        )
        response = _snapshot_response(snapshot, status=201, replayed=replayed)
        response["Location"] = f"/v1/billing_records/{snapshot.body['id']}"
        return response
    except Exception as error:  # noqa: BLE001
        return _map_error(request, error)


@csrf_exempt
def billing_record_detail_endpoint(request, record_id):
    if request.method not in ("GET", "PATCH"):
        return billing_problem(request, "method_not_allowed", allow="GET, PATCH")
    write = request.method == "PATCH"
    actor, workspace_id, rejected = _authenticate(request, write=write)
    if rejected is not None:
        return rejected
    if request.GET:
        return billing_problem(request, "validation_error", fields=[("query", "invalid")])
    if request.method == "GET":
        rejected = _reject_body(request)
        if rejected is not None:
            return rejected
        try:
            return _snapshot_response(billing_service().get_record(actor, workspace_id, record_id))
        except Exception as error:  # noqa: BLE001
            return _map_error(request, error)
    data, rejected = parse_json_body(request)
    if rejected is not None:
        return rejected
    try:
        snapshot = billing_service().update_draft(
            actor,
            workspace_id,
            record_id,
            data,
            expected_etag=request.headers.get("If-Match"),
            request_id=request.modora_request_id,
        )
        return _snapshot_response(snapshot)
    except Exception as error:  # noqa: BLE001
        return _map_error(request, error)


@csrf_exempt
def billing_record_issue_endpoint(request, record_id):
    if request.method != "POST":
        return billing_problem(request, "method_not_allowed", allow="POST")
    actor, workspace_id, rejected = _authenticate(request, write=True)
    if rejected is not None:
        return rejected
    if request.GET:
        return billing_problem(request, "validation_error", fields=[("query", "invalid")])
    rejected = _reject_body(request)
    if rejected is not None:
        return rejected
    try:
        snapshot, replayed = billing_service().issue_record(
            actor,
            workspace_id,
            record_id,
            expected_etag=request.headers.get("If-Match"),
            idempotency_key=request.headers.get("Idempotency-Key"),
            request_id=request.modora_request_id,
        )
        return _snapshot_response(snapshot, status=200, replayed=replayed)
    except Exception as error:  # noqa: BLE001
        return _map_error(request, error)


@csrf_exempt
def billing_record_void_endpoint(request, record_id):
    if request.method != "POST":
        return billing_problem(request, "method_not_allowed", allow="POST")
    actor, workspace_id, rejected = _authenticate(request, write=True)
    if rejected is not None:
        return rejected
    if request.GET:
        return billing_problem(request, "validation_error", fields=[("query", "invalid")])
    rejected = _reject_body(request)
    if rejected is not None:
        return rejected
    try:
        snapshot = billing_service().void_record(
            actor,
            workspace_id,
            record_id,
            expected_etag=request.headers.get("If-Match"),
            request_id=request.modora_request_id,
        )
        return _snapshot_response(snapshot, status=200)
    except Exception as error:  # noqa: BLE001
        return _map_error(request, error)
