import ipaddress
import json
import re
from urllib.parse import urlsplit
from uuid import UUID

from django.conf import settings
from django.core.exceptions import RequestDataTooBig, SuspiciousOperation
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt

from apps.identity.api.session_transport import permitted
from apps.identity.api.transport import source_address, unique_object
from apps.identity.application.ports import DependencyUnavailable
from apps.integrations.api.transport import metadata_body, problem
from apps.integrations.application.credential_types import (
    CredentialAuthenticationRequired,
    CredentialConflict,
    CredentialInvalid,
    CredentialKeyReused,
    CredentialNotFound,
    CredentialPermissionDenied,
    CredentialRateLimited,
    CredentialUnavailable,
)
from apps.integrations.bootstrap import credential_authentication, credential_management
from modora.api.pagination import build_page_link, page_envelope, parse_pagination

BASE = "/v1/api_credentials"
BEARER = re.compile(r"Bearer (mdc_[A-Za-z0-9_-]{43})", re.ASCII | re.IGNORECASE)


def secure_transport(request):
    if request.is_secure():
        return True
    if not settings.PLATFORM_SESSION_LOOPBACK_HTTP:
        return False
    try:
        host = urlsplit("//" + request.get_host()).hostname
        return host == "localhost" or (host is not None and ipaddress.ip_address(host).is_loopback)
    except (ValueError, SuspiciousOperation):
        return False


def workspace_scope(request):
    raw = request.headers.get("Modora-Workspace", "")
    try:
        identifier = UUID(raw)
        if str(identifier) != raw:
            raise ValueError
        return identifier
    except ValueError as error:
        raise CredentialInvalid("modora_workspace") from error


def route_id(raw):
    try:
        identifier = UUID(raw)
        if str(identifier) != raw:
            raise ValueError
        return identifier
    except ValueError as error:
        raise CredentialInvalid("id") from error


def body(request, fields):
    if request.content_type != "application/json":
        return None, problem(request, "unsupported_media_type")
    try:
        if int(request.META.get("CONTENT_LENGTH") or 0) > 8192:
            return None, problem(request, "payload_too_large")
        raw = request.body
        if len(raw) > 8192:
            return None, problem(request, "payload_too_large")
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object)
        if not isinstance(data, dict) or set(data) != set(fields):
            raise ValueError
        return data, None
    except RequestDataTooBig:
        return None, problem(request, "payload_too_large")
    except (ValueError, UnicodeError):
        raise CredentialInvalid("body") from None


def pagination(request):
    try:
        return parse_pagination(request)
    except ValueError as error:
        raise CredentialInvalid(str(error)) from None


def page_link(request, limit, cursor):
    return build_page_link(request, BASE, limit, cursor)


def error_response(request, error):
    if isinstance(error, CredentialInvalid):
        return problem(request, "validation_error", field=error.field)
    for kind, code in (
        (CredentialAuthenticationRequired, "authentication_required"),
        (CredentialPermissionDenied, "permission_denied"),
        (CredentialNotFound, "not_found"),
        (CredentialKeyReused, "idempotency_key_reused"),
        (CredentialConflict, "invalid_state_transition"),
        (CredentialUnavailable, "service_unavailable"),
        (DependencyUnavailable, "service_unavailable"),
    ):
        if isinstance(error, kind):
            return problem(request, code)
    if isinstance(error, CredentialRateLimited):
        return problem(request, "rate_limited", retry=error.retry_after)
    return problem(request, "internal_error")


def management_endpoint(request, operation, identifier=None):
    allowed = "GET, POST" if operation == "collection" else "POST"
    if request.method not in allowed.split(", "):
        return problem(request, "method_not_allowed", allow=allowed)
    if not secure_transport(request) or not permitted(request):
        return problem(request, "permission_denied")
    try:
        workspace = workspace_scope(request)
        if operation == "collection" and request.method == "GET":
            if request.body:
                raise CredentialInvalid("body")
            limit, cursor = pagination(request)
            page = credential_management().list_credentials(
                request.COOKIES.get("modora_session"),
                workspace,
                source_address(request),
                limit=limit,
                cursor=cursor,
            )
            return JsonResponse(
                page_envelope(
                    [metadata_body(item) for item in page.results],
                    page_link(request, limit, page.next),
                    page_link(request, limit, page.previous),
                )
            )
        if request.GET:
            raise CredentialInvalid("query")
        fields = ("label", "scopes") if operation == "collection" else ()
        data, rejected = body(request, fields)
        if rejected:
            return rejected
        service = credential_management()
        token = request.COOKIES.get("modora_session")
        source = source_address(request)
        key = request.headers.get("Idempotency-Key")
        if operation == "collection":
            result = service.issue_credential(
                token, workspace, source, **data, key=key, request_id=request.modora_request_id
            )
        elif operation == "rotate":
            result = service.rotate_credential(
                token,
                workspace,
                route_id(identifier),
                source,
                key=key,
                request_id=request.modora_request_id,
            )
        else:
            item = service.revoke_credential(
                token, workspace, route_id(identifier), source, request_id=request.modora_request_id
            )
            return JsonResponse(metadata_body(item))
        response = JsonResponse(
            metadata_body(result.metadata) | {"secret": result.secret},
            status=200 if result.replayed else 201,
        )
        if result.replayed:
            response["Idempotent-Replayed"] = "true"
        return response
    except Exception as error:  # noqa: BLE001
        return error_response(request, error)


@csrf_exempt
def self_endpoint(request):
    if request.method != "GET":
        return problem(request, "method_not_allowed", allow="GET")
    if not secure_transport(request):
        return problem(request, "permission_denied")
    if request.headers.get("Modora-Workspace") is not None:
        return problem(request, "validation_error", field="modora_workspace")
    if "modora_session" in request.COOKIES:
        return problem(request, "permission_denied")
    try:
        if request.GET or request.body:
            raise CredentialInvalid("query" if request.GET else "body")
        match = BEARER.fullmatch(request.headers.get("Authorization", ""))
        item = credential_authentication().inspect(
            match.group(1) if match else None, source=source_address(request)
        )
        return JsonResponse(metadata_body(item))
    except Exception as error:  # noqa: BLE001
        return error_response(request, error)
