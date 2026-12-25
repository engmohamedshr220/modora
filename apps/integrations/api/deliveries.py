import json
from urllib.parse import urlencode
from uuid import UUID

from django.core.exceptions import RequestDataTooBig
from django.http import JsonResponse

from apps.identity.api.session_transport import permitted
from apps.identity.api.transport import source_address, unique_object
from apps.identity.application.ports import DependencyUnavailable
from apps.integrations.api.credentials import secure_transport
from apps.integrations.api.transport import problem
from apps.integrations.application.delivery_history import (
    DeliveryConflict,
    DeliveryIdempotencyInProgress,
)
from apps.integrations.application.webhook_types import (
    WebhookAuthenticationRequired,
    WebhookInvalid,
    WebhookKeyReused,
    WebhookNotFound,
    WebhookPermissionDenied,
    WebhookRateLimited,
    WebhookUnavailable,
)
from apps.integrations.bootstrap import delivery_history_service
from modora.api.pagination import LIMIT_PATTERN, MAX_CURSOR_LENGTH, page_envelope

BASE = "/v1/webhook_deliveries"
LIST_QUERY_PARAMS = {
    "limit",
    "cursor",
    "endpoint_id",
    "event_type",
    "status",
    "created_from",
    "created_to",
}


def _workspace_scope(request):
    value = request.headers.get("Modora-Workspace")
    if value is None:
        raise WebhookInvalid("modora_workspace")
    try:
        identifier = UUID(value)
        if str(identifier) != value:
            raise ValueError
        return identifier
    except ValueError as error:
        raise WebhookInvalid("modora_workspace") from error


def _identifier(raw):
    try:
        parsed = UUID(raw)
        if str(parsed) != raw:
            raise ValueError
        return parsed
    except ValueError as error:
        raise WebhookNotFound from error


def _parse_list_query(request):
    if set(request.GET) - LIST_QUERY_PARAMS or any(
        len(request.GET.getlist(key)) != 1 for key in request.GET
    ):
        raise WebhookInvalid("query")
    raw_limit = request.GET.get("limit", "25")
    if not LIMIT_PATTERN.fullmatch(raw_limit) or not 1 <= int(raw_limit) <= 100:
        raise WebhookInvalid("limit")
    cursor = request.GET.get("cursor")
    if cursor is not None and (not isinstance(cursor, str) or len(cursor) > MAX_CURSOR_LENGTH):
        raise WebhookInvalid("cursor")
    filters = {
        key: request.GET.get(key)
        for key in ("endpoint_id", "event_type", "status", "created_from", "created_to")
        if key in request.GET
    }
    return int(raw_limit), cursor, filters


def _page_link(request, limit, cursor, filters):
    if cursor is None:
        return None
    params = {"limit": limit, "cursor": cursor, **filters}
    return request.build_absolute_uri(BASE + "?" + urlencode(params))


def _parse_empty_json(request):
    if request.content_type != "application/json":
        return problem(request, "unsupported_media_type")
    try:
        length = int(request.META.get("CONTENT_LENGTH") or 0)
        if length < 0:
            raise ValueError
        if length > 8192:
            return problem(request, "payload_too_large")
        raw = request.read(8193)
        if len(raw) > 8192:
            return problem(request, "payload_too_large")
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object)
        if data != {}:
            raise ValueError
        return None
    except RequestDataTooBig:
        return problem(request, "payload_too_large")
    except (ValueError, UnicodeError):
        raise WebhookInvalid("body") from None


def _error_response(request, error):
    if isinstance(error, WebhookInvalid):
        return problem(request, "validation_error", field=error.field)
    for kind, code in (
        (WebhookAuthenticationRequired, "authentication_required"),
        (WebhookPermissionDenied, "permission_denied"),
        (WebhookNotFound, "not_found"),
        (WebhookKeyReused, "idempotency_key_reused"),
        (DeliveryConflict, "invalid_state_transition"),
        (WebhookUnavailable, "service_unavailable"),
        (DependencyUnavailable, "service_unavailable"),
    ):
        if isinstance(error, kind):
            return problem(request, code)
    if isinstance(error, DeliveryIdempotencyInProgress):
        return problem(request, "idempotency_key_reused", retry=1)
    if isinstance(error, WebhookRateLimited):
        return problem(request, "rate_limited", retry=error.retry_after)
    return problem(request, "internal_error")


def delivery_endpoint(request, operation, identifier=None):
    allowed = "GET" if operation in ("collection", "detail") else "POST"
    if request.method != allowed:
        return problem(request, "method_not_allowed", allow=allowed)
    if not secure_transport(request) or not permitted(request):
        return problem(request, "permission_denied")

    try:
        workspace = _workspace_scope(request)
        token = request.COOKIES.get("modora_session")
        source = source_address(request)
        service = delivery_history_service()

        if operation == "collection":
            if request.body:
                raise WebhookInvalid("body")
            limit, cursor, filters = _parse_list_query(request)
            page = service.list_deliveries(
                token, workspace, source, limit=limit, cursor=cursor, **filters
            )
            return JsonResponse(
                page_envelope(
                    page.results,
                    _page_link(request, limit, page.next, filters),
                    _page_link(request, limit, page.previous, filters),
                )
            )

        if request.GET:
            raise WebhookInvalid("query")
        delivery_id = _identifier(identifier)

        if operation == "detail":
            if request.body:
                raise WebhookInvalid("body")
            return JsonResponse(service.get_delivery(token, workspace, delivery_id, source))

        rejected = _parse_empty_json(request)
        if rejected:
            return rejected
        outcome = service.replay_delivery(
            token,
            workspace,
            delivery_id,
            source,
            key=request.headers.get("Idempotency-Key"),
        )
        response = JsonResponse(outcome.body, status=202)
        if outcome.replayed:
            response["Idempotent-Replayed"] = "true"
        return response
    except Exception as error:  # noqa: BLE001
        return _error_response(request, error)
