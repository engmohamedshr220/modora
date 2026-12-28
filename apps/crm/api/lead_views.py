from uuid import UUID

from django.core.exceptions import RequestDataTooBig
from django.http import JsonResponse
from django.middleware.csrf import CsrfViewMiddleware
from django.views.decorators.csrf import csrf_exempt

from apps.crm.api.serializers import build_page_link, parse_json_body, parse_list_query
from apps.crm.api.transport import crm_problem
from apps.crm.application.ports import (
    LeadCredentialActor,
    LeadEntitlementRequired,
    LeadNotFound,
    LeadPermissionDenied,
    LeadPreconditionRequired,
    LeadSessionActor,
    LeadValidation,
    RateLimited,
    StaleLead,
    Unavailable,
)
from apps.crm.bootstrap import deal_service, lead_service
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

READ_SCOPE = "crm:read"
WRITE_SCOPE = "crm:write"


def _bearer_unauthorized(request):
    response = crm_problem(request, "authentication_required")
    response["WWW-Authenticate"] = "Bearer"
    return response


def _map_error(request, error):
    if isinstance(error, (AuthenticationRequired, CredentialAuthenticationRequired)):
        return _bearer_unauthorized(request)
    if isinstance(error, (LeadNotFound,)):
        return crm_problem(request, "not_found")
    if isinstance(error, (LeadPermissionDenied, CredentialPermissionDenied)):
        return crm_problem(request, "permission_denied")
    if isinstance(error, LeadEntitlementRequired):
        return crm_problem(request, "entitlement_required")
    if isinstance(error, LeadValidation):
        return crm_problem(request, "validation_error", fields=error.errors)
    if isinstance(error, LeadPreconditionRequired):
        return crm_problem(request, "precondition_required")
    if isinstance(error, StaleLead):
        return crm_problem(request, "precondition_failed")
    if isinstance(error, IdempotencyKeyInvalid):
        return crm_problem(request, "validation_error", fields=[("idempotency_key", "invalid")])
    if isinstance(error, IdempotencyKeyReused):
        return crm_problem(request, "idempotency_key_reused")
    if isinstance(error, IdempotencyInProgress):
        return crm_problem(request, "idempotency_in_progress", retry=1)
    if isinstance(error, (RateLimited, CredentialRateLimited)):
        return crm_problem(request, "rate_limited", retry=error.retry_after)
    if isinstance(error, (Unavailable, CredentialUnavailable)):
        return crm_problem(
            request, "service_unavailable", retry=getattr(error, "retry_after", None)
        )
    return crm_problem(request, "internal_error")


def _session_scope(request):
    raw = request.headers.get("Modora-Workspace")
    if raw is None:
        return None, crm_problem(
            request, "validation_error", fields=[("modora_workspace", "required")]
        )
    try:
        workspace_id = UUID(raw)
        if str(workspace_id) != raw:
            raise ValueError
    except (ValueError, TypeError):
        return None, crm_problem(
            request, "validation_error", fields=[("modora_workspace", "invalid")]
        )
    return workspace_id, None


def _reject_get_body(request):
    try:
        if int(request.META.get("CONTENT_LENGTH") or 0) or request.read(1):
            return crm_problem(request, "validation_error", fields=[("body", "invalid")])
    except (ValueError, RequestDataTooBig):
        return crm_problem(request, "validation_error", fields=[("body", "invalid")])
    return None


def _authenticate(request, *, write, required_scope=None):
    if request.headers.get("Authorization") is not None:
        if (
            not secure_transport(request)
            or request.COOKIES.get("modora_session")
            or request.headers.get("Modora-Workspace") is not None
        ):
            return None, None, crm_problem(request, "permission_denied")
        match = BEARER.fullmatch(request.headers.get("Authorization", ""))
        if not match:
            return None, None, _bearer_unauthorized(request)
        source = source_address(request)
        try:
            principal = credential_authentication().authenticate_credential(
                match.group(1), source=source
            )
        except CredentialAuthenticationRequired:
            return None, None, _bearer_unauthorized(request)
        except CredentialRateLimited as error:
            return None, None, crm_problem(request, "rate_limited", retry=error.retry_after)
        except CredentialUnavailable:
            return None, None, crm_problem(request, "service_unavailable")
        required = required_scope or (WRITE_SCOPE if write else READ_SCOPE)
        accepted = (required,) if isinstance(required, str) else required
        if not any(scope in principal.scopes for scope in accepted):
            return None, None, crm_problem(request, "permission_denied")
        actor = LeadCredentialActor(principal.credential_id, principal.workspace_id, source)
        return actor, principal.workspace_id, None

    if not permitted(request):
        return None, None, crm_problem(request, "permission_denied")
    if write:
        denied = CsrfViewMiddleware(lambda req: None).process_view(
            request, lambda req: None, (), {}
        )
        if denied is not None:
            return None, None, denied
    workspace_id, rejected = _session_scope(request)
    if rejected is not None:
        return None, None, rejected
    actor = LeadSessionActor(request.COOKIES.get("modora_session", ""), source_address(request))
    return actor, workspace_id, None


def _snapshot_response(snapshot, *, status=200, replayed=False):
    response = JsonResponse(snapshot.body, status=status)
    response["ETag"] = snapshot.etag
    if replayed:
        response["Idempotent-Replayed"] = "true"
    return response


@csrf_exempt
def leads_collection_endpoint(request):
    if request.method not in ("GET", "POST"):
        return crm_problem(request, "method_not_allowed", allow="GET, POST")
    write = request.method == "POST"
    actor, workspace_id, rejected = _authenticate(request, write=write)
    if rejected is not None:
        return rejected
    if request.method == "GET":
        rejected = _reject_get_body(request)
        if rejected is not None:
            return rejected
        parsed, rejected = parse_list_query(request)
        if rejected is not None:
            return rejected
        limit, cursor, filters = parsed
        try:
            page = lead_service().list(
                actor, workspace_id, limit=limit, cursor=cursor, filters=filters
            )
            return JsonResponse(
                page_envelope(
                    page.results,
                    build_page_link(request, "/v1/leads", limit, page.next_cursor, filters),
                    build_page_link(request, "/v1/leads", limit, page.previous_cursor, filters),
                )
            )
        except Exception as error:  # noqa: BLE001
            return _map_error(request, error)

    if request.GET:
        return crm_problem(request, "validation_error", fields=[("query", "invalid")])
    data, rejected = parse_json_body(request)
    if rejected is not None:
        return rejected
    try:
        snapshot, replayed = lead_service().create(
            actor,
            workspace_id,
            data,
            idempotency_key=request.headers.get("Idempotency-Key"),
            request_id=request.modora_request_id,
        )
        response = _snapshot_response(snapshot, status=201, replayed=replayed)
        response["Location"] = f"/v1/leads/{snapshot.body['id']}"
        return response
    except Exception as error:  # noqa: BLE001
        return _map_error(request, error)


@csrf_exempt
def lead_detail_endpoint(request, lead_id):
    if request.method not in ("GET", "PATCH"):
        return crm_problem(request, "method_not_allowed", allow="GET, PATCH")
    write = request.method == "PATCH"
    actor, workspace_id, rejected = _authenticate(request, write=write)
    if rejected is not None:
        return rejected
    if request.GET:
        return crm_problem(request, "validation_error", fields=[("query", "invalid")])
    if request.method == "GET":
        rejected = _reject_get_body(request)
        if rejected is not None:
            return rejected
        try:
            response = _snapshot_response(lead_service().read(actor, workspace_id, lead_id))
            try:
                deal_id = deal_service().related_link(actor, workspace_id, lead_id, admit=False)
            except (LeadNotFound, LeadPermissionDenied, LeadEntitlementRequired):
                deal_id = None
            if deal_id is not None:
                response["Link"] = f'</v1/deals/{deal_id}>; rel="related"'
            return response
        except Exception as error:  # noqa: BLE001
            return _map_error(request, error)
    data, rejected = parse_json_body(request)
    if rejected is not None:
        return rejected
    try:
        snapshot = lead_service().update(
            actor,
            workspace_id,
            lead_id,
            data,
            expected_etag=request.headers.get("If-Match"),
            request_id=request.modora_request_id,
        )
        return _snapshot_response(snapshot)
    except Exception as error:  # noqa: BLE001
        return _map_error(request, error)


@csrf_exempt
def lead_assignees_endpoint(request):
    if request.method != "GET":
        return crm_problem(request, "method_not_allowed", allow="GET")
    actor, workspace_id, rejected = _authenticate(request, write=True)
    if rejected is not None:
        return rejected
    rejected = _reject_get_body(request)
    if rejected is not None:
        return rejected
    parsed, rejected = parse_list_query(request, assignees=True)
    if rejected is not None:
        return rejected
    limit, cursor, filters = parsed
    try:
        page = lead_service().list_assignees(
            actor,
            workspace_id,
            limit=limit,
            cursor=cursor,
            branch_id=filters.get("branch_id"),
            department_id=filters.get("department_id"),
            branch_supplied="branch_id" in filters,
            department_supplied="department_id" in filters,
            include_all_visible=filters.get("visible") == "1",
        )
        return JsonResponse(
            page_envelope(
                page.results,
                build_page_link(request, "/v1/lead_assignees", limit, page.next_cursor, filters),
                build_page_link(
                    request, "/v1/lead_assignees", limit, page.previous_cursor, filters
                ),
            )
        )
    except Exception as error:  # noqa: BLE001
        return _map_error(request, error)
