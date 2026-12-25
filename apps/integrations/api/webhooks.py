import json
from uuid import UUID

from django.core.exceptions import RequestDataTooBig
from django.http import JsonResponse

from apps.identity.api.session_transport import permitted
from apps.identity.api.transport import source_address, unique_object
from apps.identity.application.ports import DependencyUnavailable
from apps.integrations.api.credentials import secure_transport
from apps.integrations.api.transport import problem, timestamp
from apps.integrations.application.webhook_types import (
    WebhookAuthenticationRequired,
    WebhookInvalid,
    WebhookKeyReused,
    WebhookNotFound,
    WebhookPermissionDenied,
    WebhookRateLimited,
    WebhookUnavailable,
)
from apps.integrations.bootstrap import webhook_management
from modora.api.pagination import build_page_link, page_envelope, parse_pagination

BASE = "/v1/webhook_endpoints"


def _webhook_body(item, *, signing_secret=None):
    payload = {
        "id": str(item.id),
        "workspace_id": str(item.workspace_id),
        "label": item.label,
        "url": item.url,
        "event_types": list(item.event_types),
        "status": item.status,
        "signing_secret_prefix": item.signing_secret_prefix,
        "signing_secret_overlap_until": timestamp(item.signing_secret_overlap_until),
        "created_at": timestamp(item.created_at),
        "updated_at": timestamp(item.updated_at),
    }
    if signing_secret is not None:
        payload["signing_secret"] = signing_secret
    return payload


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


def _parse_json_body(request, *, exact_fields=None, allowed_fields=None):
    if request.content_type != "application/json":
        return None, problem(request, "unsupported_media_type")
    try:
        length = int(request.META.get("CONTENT_LENGTH") or 0)
        if length < 0:
            raise ValueError
        if length > 8192:
            return None, problem(request, "payload_too_large")
        raw = request.read(8193)
        if len(raw) > 8192:
            return None, problem(request, "payload_too_large")
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object)
        if not isinstance(data, dict):
            raise ValueError
        if exact_fields is not None and set(data) != set(exact_fields):
            raise ValueError
        if allowed_fields is not None and (not data or set(data) - set(allowed_fields)):
            raise ValueError
        return data, None
    except RequestDataTooBig:
        return None, problem(request, "payload_too_large")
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
        (WebhookUnavailable, "service_unavailable"),
        (DependencyUnavailable, "service_unavailable"),
    ):
        if isinstance(error, kind):
            return problem(request, code)
    if isinstance(error, WebhookRateLimited):
        return problem(request, "rate_limited", retry=error.retry_after)
    return problem(request, "internal_error")


def webhook_endpoint(request, operation, identifier=None):
    allowed_map = {
        "collection": "GET, POST",
        "detail": "GET, PATCH",
        "rotate_secret": "POST",
        "disable": "POST",
        "enable": "POST",
    }
    allowed = allowed_map[operation]
    if request.method not in allowed.split(", "):
        return problem(request, "method_not_allowed", allow=allowed)
    if not secure_transport(request) or not permitted(request):
        return problem(request, "permission_denied")

    try:
        workspace = _workspace_scope(request)
        token = request.COOKIES.get("modora_session")
        source = source_address(request)
        service = webhook_management()

        if operation == "collection" and request.method == "GET":
            if request.body:
                raise WebhookInvalid("body")
            try:
                limit, cursor = parse_pagination(request)
            except ValueError as error:
                raise WebhookInvalid(str(error)) from None
            page = service.list_endpoints(token, workspace, source, limit=limit, cursor=cursor)
            return JsonResponse(
                page_envelope(
                    [_webhook_body(item) for item in page.results],
                    build_page_link(request, BASE, limit, page.next),
                    build_page_link(request, BASE, limit, page.previous),
                )
            )

        if request.GET:
            raise WebhookInvalid("query")

        if operation == "detail" and request.method == "GET":
            if request.body:
                raise WebhookInvalid("body")
            item = service.get_endpoint(token, workspace, _identifier(identifier), source)
            return JsonResponse(_webhook_body(item))

        if operation == "collection" and request.method == "POST":
            data, rejected = _parse_json_body(request, exact_fields=("label", "url", "event_types"))
            if rejected:
                return rejected
            result = service.create_endpoint(
                token,
                workspace,
                source,
                label=data["label"],
                url=data["url"],
                event_types=data["event_types"],
                key=request.headers.get("Idempotency-Key"),
            )
            response = JsonResponse(
                _webhook_body(result.endpoint, signing_secret=result.signing_secret),
                status=200 if result.replayed else 201,
            )
            if result.replayed:
                response["Idempotent-Replayed"] = "true"
            return response

        if operation == "detail" and request.method == "PATCH":
            data, rejected = _parse_json_body(
                request, allowed_fields=("label", "url", "event_types")
            )
            if rejected:
                return rejected
            item = service.update_endpoint(
                token, workspace, _identifier(identifier), source, updates=data
            )
            return JsonResponse(_webhook_body(item))

        data, rejected = _parse_json_body(request, exact_fields=())
        if rejected:
            return rejected
        endpoint_id = _identifier(identifier)

        if operation == "rotate_secret":
            result = service.rotate_secret(
                token,
                workspace,
                endpoint_id,
                source,
                key=request.headers.get("Idempotency-Key"),
            )
            response = JsonResponse(
                _webhook_body(result.endpoint, signing_secret=result.signing_secret),
                status=200,
            )
            if result.replayed:
                response["Idempotent-Replayed"] = "true"
            return response

        if operation == "disable":
            item = service.disable_endpoint(token, workspace, endpoint_id, source)
            return JsonResponse(_webhook_body(item))

        item = service.enable_endpoint(token, workspace, endpoint_id, source)
        return JsonResponse(_webhook_body(item))
    except Exception as error:  # noqa: BLE001
        return _error_response(request, error)
