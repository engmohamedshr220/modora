"""HTTP views for provider-neutral payments and public inbound webhooks.

Strict DDD boundary: views NEVER import domain/, models.py, infrastructure/, or gateways/.
"""

from uuid import UUID

from django.core.exceptions import RequestDataTooBig
from django.http import JsonResponse
from django.middleware.csrf import CsrfViewMiddleware
from django.views.decorators.csrf import csrf_exempt

from apps.identity.api.session_transport import permitted
from apps.identity.api.transport import source_address
from apps.integrations.api.credentials import BEARER, secure_transport
from apps.integrations.application.credential_types import (
    CredentialAuthenticationRequired,
    CredentialRateLimited,
    CredentialUnavailable,
)
from apps.integrations.bootstrap import credential_authentication
from apps.payments.api.errors import map_payment_error
from apps.payments.api.serializers import (
    build_page_link,
    parse_attempt_list_query,
    parse_if_match,
    parse_json_body,
    parse_refund_list_query,
    read_raw_body,
)
from apps.payments.api.transport import payment_problem
from apps.payments.application.ports import PaymentCredentialActor, PaymentSessionActor
from apps.payments.bootstrap import (
    gateway_config_service,
    payment_service,
    refund_service,
    webhook_service,
)
from modora.api.pagination import page_envelope

READ_SCOPE = "payments:read"
WRITE_SCOPE = "payments:write"
REFUND_SCOPE = "payments:refund"


def _bearer_unauthorized(request):
    response = payment_problem(request, "authentication_required")
    response["WWW-Authenticate"] = "Bearer"
    return response


def _session_workspace_id(request):
    raw = request.headers.get("Modora-Workspace")
    if raw is None:
        return None, payment_problem(
            request, "validation_error", fields=[("modora_workspace", "required")]
        )
    try:
        workspace_id = UUID(raw)
        if str(workspace_id) != raw:
            raise ValueError
    except (ValueError, TypeError):
        return None, payment_problem(
            request, "validation_error", fields=[("modora_workspace", "invalid")]
        )
    return workspace_id, None


def _reject_get_body(request):
    try:
        if int(request.META.get("CONTENT_LENGTH") or 0) or request.read(1):
            return payment_problem(request, "validation_error", fields=[("body", "invalid")])
    except (ValueError, RequestDataTooBig):
        return payment_problem(request, "validation_error", fields=[("body", "invalid")])
    return None


def _authenticate(request, *, write: bool, required_scope: str | None = None):
    if request.headers.get("Authorization") is not None:
        if (
            not secure_transport(request)
            or request.COOKIES.get("modora_session")
            or request.headers.get("Modora-Workspace") is not None
        ):
            return None, None, payment_problem(request, "forbidden")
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
            return None, None, payment_problem(request, "rate_limited", retry=error.retry_after)
        except CredentialUnavailable:
            return None, None, payment_problem(request, "service_unavailable")
        needed = required_scope or (WRITE_SCOPE if write else READ_SCOPE)
        if needed not in principal.scopes:
            return None, None, payment_problem(request, "forbidden")
        actor = PaymentCredentialActor(principal.credential_id, principal.workspace_id, source)
        return actor, principal.workspace_id, None

    if not permitted(request):
        return None, None, payment_problem(request, "forbidden")
    if write:
        denied = CsrfViewMiddleware(lambda req: None).process_view(
            request, lambda req: None, (), {}
        )
        if denied is not None:
            return None, None, denied
    workspace_id, rejected = _session_workspace_id(request)
    if rejected is not None:
        return None, None, rejected
    actor = PaymentSessionActor(request.COOKIES.get("modora_session", ""), source_address(request))
    return actor, workspace_id, None


@csrf_exempt
def gateway_configs_collection_endpoint(request):
    if request.method not in ("GET", "POST"):
        return payment_problem(request, "method_not_allowed", allow="GET, POST")
    write = request.method == "POST"
    actor, workspace_id, rejected = _authenticate(request, write=write)
    if rejected is not None:
        return rejected
    if request.method == "GET":
        rejected = _reject_get_body(request)
        if rejected is not None:
            return rejected
        if request.GET:
            return payment_problem(request, "validation_error", fields=[("query", "invalid")])
        try:
            payload = gateway_config_service().list_configs(actor, workspace_id)
            return JsonResponse(payload, status=200)
        except Exception as error:  # noqa: BLE001
            return map_payment_error(request, error)

    if request.GET:
        return payment_problem(request, "validation_error", fields=[("query", "invalid")])
    data, rejected = parse_json_body(request)
    if rejected is not None:
        return rejected
    try:
        dto = gateway_config_service().create_config(
            actor,
            workspace_id,
            data,
            request_id=request.modora_request_id,
        )
        response = JsonResponse(dto.to_dict(), status=201)
        response["ETag"] = f'"{dto.version}"'
        response["Location"] = f"/v1/payment_gateways/{dto.id}"
        return response
    except Exception as error:  # noqa: BLE001
        return map_payment_error(request, error)


@csrf_exempt
def gateway_config_detail_endpoint(request, config_id):
    if request.method not in ("GET", "PATCH"):
        return payment_problem(request, "method_not_allowed", allow="GET, PATCH")
    write = request.method == "PATCH"
    actor, workspace_id, rejected = _authenticate(request, write=write)
    if rejected is not None:
        return rejected
    if request.GET:
        return payment_problem(request, "validation_error", fields=[("query", "invalid")])
    if request.method == "GET":
        rejected = _reject_get_body(request)
        if rejected is not None:
            return rejected
        try:
            dto = gateway_config_service().get_config(actor, workspace_id, config_id)
            response = JsonResponse(dto.to_dict(), status=200)
            response["ETag"] = f'"{dto.version}"'
            return response
        except Exception as error:  # noqa: BLE001
            return map_payment_error(request, error)

    expected_version, rejected = parse_if_match(request)
    if rejected is not None:
        return rejected
    data, rejected = parse_json_body(request)
    if rejected is not None:
        return rejected
    try:
        dto = gateway_config_service().update_config(
            actor,
            workspace_id,
            config_id,
            data,
            expected_version=expected_version,
            request_id=request.modora_request_id,
        )
        response = JsonResponse(dto.to_dict(), status=200)
        response["ETag"] = f'"{dto.version}"'
        return response
    except Exception as error:  # noqa: BLE001
        return map_payment_error(request, error)


@csrf_exempt
def checkout_endpoint(request):
    if request.method != "POST":
        return payment_problem(request, "method_not_allowed", allow="POST")
    actor, workspace_id, rejected = _authenticate(request, write=True)
    if rejected is not None:
        return rejected
    if request.GET:
        return payment_problem(request, "validation_error", fields=[("query", "invalid")])
    data, rejected = parse_json_body(request)
    if rejected is not None:
        return rejected
    try:
        dto, replayed = payment_service().initiate_checkout(
            actor,
            workspace_id,
            data,
            idempotency_key=request.headers.get("Idempotency-Key"),
            request_id=request.modora_request_id,
        )
        response = JsonResponse(dto.to_dict(), status=201)
        response["ETag"] = dto.etag
        response["Location"] = f"/v1/payments/attempts/{dto.id}"
        if replayed:
            response["Idempotent-Replayed"] = "true"
        return response
    except Exception as error:  # noqa: BLE001
        return map_payment_error(request, error)


@csrf_exempt
def attempts_collection_endpoint(request):
    if request.method != "GET":
        return payment_problem(request, "method_not_allowed", allow="GET")
    actor, workspace_id, rejected = _authenticate(request, write=False)
    if rejected is not None:
        return rejected
    rejected = _reject_get_body(request)
    if rejected is not None:
        return rejected
    parsed, rejected = parse_attempt_list_query(request)
    if rejected is not None:
        return rejected
    limit, cursor, filters = parsed
    try:
        page = payment_service().list_attempts(
            actor, workspace_id, limit=limit, cursor=cursor, **filters
        )
        return JsonResponse(
            page_envelope(
                page.results,
                build_page_link(request, "/v1/payments/attempts", limit, page.next_cursor, filters),
                build_page_link(
                    request, "/v1/payments/attempts", limit, page.previous_cursor, filters
                ),
            ),
            status=200,
        )
    except Exception as error:  # noqa: BLE001
        return map_payment_error(request, error)


@csrf_exempt
def attempt_detail_endpoint(request, attempt_id):
    if request.method != "GET":
        return payment_problem(request, "method_not_allowed", allow="GET")
    actor, workspace_id, rejected = _authenticate(request, write=False)
    if rejected is not None:
        return rejected
    rejected = _reject_get_body(request)
    if rejected is not None:
        return rejected
    if request.GET:
        return payment_problem(request, "validation_error", fields=[("query", "invalid")])
    try:
        dto = payment_service().get_attempt(actor, workspace_id, attempt_id)
        response = JsonResponse(dto.to_dict(), status=200)
        response["ETag"] = dto.etag
        return response
    except Exception as error:  # noqa: BLE001
        return map_payment_error(request, error)


@csrf_exempt
def attempt_reconcile_endpoint(request, attempt_id):
    if request.method != "POST":
        return payment_problem(request, "method_not_allowed", allow="POST")
    actor, workspace_id, rejected = _authenticate(request, write=True)
    if rejected is not None:
        return rejected
    if request.GET:
        return payment_problem(request, "validation_error", fields=[("query", "invalid")])
    try:
        dto = payment_service().reconcile_attempt(
            actor, workspace_id, attempt_id, request_id=request.modora_request_id
        )
        response = JsonResponse(dto.to_dict(), status=200)
        response["ETag"] = dto.etag
        return response
    except Exception as error:  # noqa: BLE001
        return map_payment_error(request, error)


@csrf_exempt
def attempt_resolve_reconciliation_endpoint(request, attempt_id):
    if request.method != "POST":
        return payment_problem(request, "method_not_allowed", allow="POST")
    actor, workspace_id, rejected = _authenticate(request, write=True)
    if rejected is not None:
        return rejected
    if request.GET:
        return payment_problem(request, "validation_error", fields=[("query", "invalid")])
    expected_version, rejected = parse_if_match(request)
    if rejected is not None:
        return rejected
    data, rejected = parse_json_body(request, allow_empty=True)
    if rejected is not None:
        return rejected
    try:
        dto = payment_service().resolve_reconciliation(
            actor,
            workspace_id,
            attempt_id,
            data,
            expected_version=expected_version,
            request_id=request.modora_request_id,
        )
        response = JsonResponse(dto.to_dict(), status=200)
        response["ETag"] = dto.etag
        return response
    except Exception as error:  # noqa: BLE001
        return map_payment_error(request, error)


@csrf_exempt
def attempt_refunds_endpoint(request, attempt_id):
    if request.method != "POST":
        return payment_problem(request, "method_not_allowed", allow="POST")
    actor, workspace_id, rejected = _authenticate(request, write=True, required_scope=REFUND_SCOPE)
    if rejected is not None:
        return rejected
    if request.GET:
        return payment_problem(request, "validation_error", fields=[("query", "invalid")])
    data, rejected = parse_json_body(request)
    if rejected is not None:
        return rejected
    try:
        dto, replayed = refund_service().create_refund(
            actor,
            workspace_id,
            attempt_id,
            data,
            idempotency_key=request.headers.get("Idempotency-Key"),
            request_id=request.modora_request_id,
        )
        response = JsonResponse(dto.to_dict(), status=201)
        response["Location"] = f"/v1/payments/refunds/{dto.id}"
        if replayed:
            response["Idempotent-Replayed"] = "true"
        return response
    except Exception as error:  # noqa: BLE001
        return map_payment_error(request, error)


@csrf_exempt
def refunds_collection_endpoint(request):
    if request.method != "GET":
        return payment_problem(request, "method_not_allowed", allow="GET")
    actor, workspace_id, rejected = _authenticate(request, write=False)
    if rejected is not None:
        return rejected
    rejected = _reject_get_body(request)
    if rejected is not None:
        return rejected
    parsed, rejected = parse_refund_list_query(request)
    if rejected is not None:
        return rejected
    limit, cursor, filters = parsed
    try:
        page = refund_service().list_refunds(
            actor, workspace_id, limit=limit, cursor=cursor, **filters
        )
        return JsonResponse(
            page_envelope(
                page.results,
                build_page_link(request, "/v1/payments/refunds", limit, page.next_cursor, filters),
                build_page_link(
                    request, "/v1/payments/refunds", limit, page.previous_cursor, filters
                ),
            ),
            status=200,
        )
    except Exception as error:  # noqa: BLE001
        return map_payment_error(request, error)


@csrf_exempt
def refund_detail_endpoint(request, refund_id):
    if request.method != "GET":
        return payment_problem(request, "method_not_allowed", allow="GET")
    actor, workspace_id, rejected = _authenticate(request, write=False)
    if rejected is not None:
        return rejected
    rejected = _reject_get_body(request)
    if rejected is not None:
        return rejected
    if request.GET:
        return payment_problem(request, "validation_error", fields=[("query", "invalid")])
    try:
        dto = refund_service().get_refund(actor, workspace_id, refund_id)
        return JsonResponse(dto.to_dict(), status=200)
    except Exception as error:  # noqa: BLE001
        return map_payment_error(request, error)


@csrf_exempt
def refund_reconcile_endpoint(request, refund_id):
    if request.method != "POST":
        return payment_problem(request, "method_not_allowed", allow="POST")
    actor, workspace_id, rejected = _authenticate(request, write=True, required_scope=REFUND_SCOPE)
    if rejected is not None:
        return rejected
    data, rejected = parse_json_body(request, allow_empty=True)
    if rejected is not None:
        return rejected
    if request.GET or data:
        field = "query" if request.GET else "body"
        return payment_problem(request, "validation_error", fields=[(field, "invalid")])
    try:
        dto = refund_service().reconcile_refund(
            actor, workspace_id, refund_id, request_id=request.modora_request_id
        )
        return JsonResponse(dto.to_dict(), status=200)
    except Exception as error:  # noqa: BLE001
        return map_payment_error(request, error)


@csrf_exempt
def payment_webhook_endpoint(request, provider, config_id):
    """Public unauthenticated provider webhook receiver verified strictly by signature."""
    if request.method != "POST":
        return payment_problem(request, "method_not_allowed", allow="POST")
    raw_body, rejected = read_raw_body(request)
    if rejected is not None:
        return rejected
    headers = {key: value for key, value in request.headers.items()}
    try:
        result = webhook_service().handle_webhook(
            provider=provider,
            config_id=config_id,
            raw_body=raw_body,
            headers=headers,
            source=source_address(request),
            request_id=request.modora_request_id,
        )
        return JsonResponse(result.to_dict(), status=200)
    except Exception as error:  # noqa: BLE001
        return map_payment_error(request, error)
