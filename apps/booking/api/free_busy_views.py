"""Thin HTTP transport views for cross-workspace free/busy sharing (P13.02)."""

from __future__ import annotations

import json
import re
from datetime import date
from urllib.parse import urlencode
from uuid import UUID

from django.core.exceptions import RequestDataTooBig
from django.http import JsonResponse
from django.middleware.csrf import CsrfViewMiddleware
from django.views.decorators.csrf import csrf_exempt

from apps.booking.application.authority import BookingCredential, BookingNotFound, BookingSession
from apps.booking.application.free_busy import (
    CrossWorkspaceFreeBusyQuery,
    FreeBusyConflict,
    FreeBusyPreconditionRequired,
    FreeBusyStateConflict,
    FreeBusyValidation,
    StaleFreeBusyGrant,
)
from apps.booking.bootstrap import free_busy_service
from apps.catalog.api.transport import profile_scope
from apps.catalog.application.ports import RateLimited, Unavailable
from apps.identity.api.session_transport import permitted
from apps.identity.api.transport import locale_for, source_address, unique_object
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
from apps.workspaces.application.ports import EntitlementRequired
from modora.api.pagination import page_envelope
from modora.api.transport import problem_response

READ_SCOPE = "appointments:read"
WRITE_SCOPE = "appointments:write"
MAX_BODY_BYTES = 8192
MAX_CURSOR_LENGTH = 512
_LIMIT_PATTERN = re.compile(r"[0-9]{1,3}", re.ASCII)
_GRANT_QUERY_KEYS = frozenset({"limit", "cursor", "direction", "status", "subject_type"})
_FREE_BUSY_REQUIRED_KEYS = frozenset({"grant_id", "start_date", "end_date"})

PROBLEMS = {
    "validation_error": (400, "Check the submitted fields.", "تحقق من الحقول المدخلة."),
    "authentication_required": (401, "Please sign in again.", "يرجى تسجيل الدخول مجدداً."),
    "permission_denied": (403, "This request is not permitted.", "هذا الطلب غير مسموح."),
    "entitlement_required": (
        403,
        "This module is not enabled for the workspace.",
        "هذه الوحدة غير مفعلة لمساحة العمل.",
    ),
    "not_found": (404, "Free/busy grant not found.", "إذن مشاركة الأوقات غير موجود."),
    "method_not_allowed": (405, "This method is not allowed.", "طريقة الطلب غير مسموحة."),
    "conflict": (
        409,
        "This grant conflicts with an existing open grant or inactive subject.",
        "يتعارض هذا الإذن مع إذن مفتوح موجود أو عنصر غير نشط.",
    ),
    "invalid_state_transition": (
        409,
        "This grant cannot transition from its current status.",
        "لا يمكن تغيير حالة هذا الإذن من حالته الحالية.",
    ),
    "idempotency_key_reused": (
        409,
        "This attempt has different details.",
        "تختلف تفاصيل هذه المحاولة.",
    ),
    "idempotency_in_progress": (409, "This attempt is in progress.", "هذه المحاولة قيد التنفيذ."),
    "precondition_failed": (
        412,
        "Reload and review the latest grant.",
        "أعد تحميل الإذن الأخير وراجعه.",
    ),
    "payload_too_large": (413, "The request is too large.", "حجم الطلب كبير جداً."),
    "unsupported_media_type": (415, "Send JSON for this action.", "أرسل الطلب بصيغة JSON."),
    "precondition_required": (
        428,
        "Read the current grant and retry with its ETag.",
        "اقرأ الإذن الحالي وأعد المحاولة باستخدام وسمه.",
    ),
    "rate_limited": (429, "Please wait before trying again.", "يرجى الانتظار قبل المحاولة مجدداً."),
    "service_unavailable": (
        503,
        "Free/busy sharing is temporarily unavailable.",
        "خدمة مشاركة الأوقات غير متاحة مؤقتاً.",
    ),
    "internal_error": (500, "An unexpected error occurred.", "حدث خطأ غير متوقع."),
}

FIELDS = {
    "required": ("This field is required.", "هذا الحقل مطلوب."),
    "invalid": ("Enter a valid value.", "أدخل قيمة صالحة."),
}


def _problem(request, code, *, fields=(), retry=None, allow=None):
    status, en, ar = PROBLEMS[code]
    arabic = locale_for(request) == "ar"
    errors = [
        {"field": field, "code": reason, "message": FIELDS[reason][int(arabic)]}
        for field, reason in fields
    ]
    return problem_response(request, code, status, en, ar, errors=errors, retry=retry, allow=allow)


def _bearer_unauthorized(request):
    response = _problem(request, "authentication_required")
    response["WWW-Authenticate"] = "Bearer"
    return response


def _map_error(request, error):
    if isinstance(error, AuthenticationRequired):
        return _problem(request, "authentication_required")
    if isinstance(error, CredentialAuthenticationRequired):
        return _bearer_unauthorized(request)
    if isinstance(error, CredentialPermissionDenied):
        return _problem(request, "permission_denied")
    if isinstance(error, EntitlementRequired):
        return _problem(request, "entitlement_required")
    if isinstance(error, BookingNotFound):
        return _problem(request, "not_found")
    if isinstance(error, FreeBusyValidation):
        return _problem(request, "validation_error", fields=error.errors)
    if isinstance(error, FreeBusyConflict):
        return _problem(request, "conflict")
    if isinstance(error, FreeBusyStateConflict):
        return _problem(request, "invalid_state_transition")
    if isinstance(error, FreeBusyPreconditionRequired):
        return _problem(request, "precondition_required")
    if isinstance(error, StaleFreeBusyGrant):
        return _problem(request, "precondition_failed")
    if isinstance(error, IdempotencyKeyInvalid):
        return _problem(request, "validation_error", fields=[("idempotency_key", "invalid")])
    if isinstance(error, IdempotencyKeyReused):
        return _problem(request, "idempotency_key_reused")
    if isinstance(error, IdempotencyInProgress):
        return _problem(request, "idempotency_in_progress", retry=1)
    if isinstance(error, RateLimited):
        return _problem(request, "rate_limited", retry=error.retry_after)
    if isinstance(error, Unavailable):
        return _problem(request, "service_unavailable", retry=error.retry_after)
    return _problem(request, "internal_error")


def _snapshot_response(snapshot, *, status=200, replayed=False):
    response = JsonResponse(snapshot.body, status=status)
    response["ETag"] = snapshot.etag
    if replayed:
        response["Idempotent-Replayed"] = "true"
    return response


def _reject_body(request):
    try:
        if int(request.META.get("CONTENT_LENGTH") or 0) or request.read(1):
            return _problem(request, "validation_error", fields=[("body", "invalid")])
    except (ValueError, RequestDataTooBig):
        return _problem(request, "validation_error", fields=[("body", "invalid")])
    return None


def _parse_json_body(request, *, allow_empty=False):
    if allow_empty:
        try:
            length = int(request.META.get("CONTENT_LENGTH") or 0)
        except ValueError:
            return None, _problem(request, "validation_error", fields=[("body", "invalid")])
        if length == 0:
            raw = request.read(1)
            if not raw:
                return {}, None
            if request.content_type != "application/json":
                return None, _problem(request, "unsupported_media_type")
            rest = request.read(MAX_BODY_BYTES)
            body = raw + rest
            if len(body) > MAX_BODY_BYTES:
                return None, _problem(request, "payload_too_large")
            try:
                data = json.loads(body.decode("utf-8"), object_pairs_hook=unique_object)
            except (ValueError, UnicodeError, RequestDataTooBig, RecursionError):
                return None, _problem(request, "validation_error", fields=[("body", "invalid")])
            if not isinstance(data, dict):
                return None, _problem(request, "validation_error", fields=[("body", "invalid")])
            return data, None

    if request.content_type != "application/json":
        return None, _problem(request, "unsupported_media_type")
    try:
        length = int(request.META.get("CONTENT_LENGTH") or 0)
        if length < 0:
            raise ValueError
        if length > MAX_BODY_BYTES:
            return None, _problem(request, "payload_too_large")
        body = request.read(MAX_BODY_BYTES + 1)
        if len(body) > MAX_BODY_BYTES:
            return None, _problem(request, "payload_too_large")
        data = json.loads(body.decode("utf-8"), object_pairs_hook=unique_object)
    except (ValueError, UnicodeError, RequestDataTooBig, RecursionError):
        return None, _problem(request, "validation_error", fields=[("body", "invalid")])
    if not isinstance(data, dict):
        return None, _problem(request, "validation_error", fields=[("body", "invalid")])
    return data, None


def _authenticate(request, *, allowed_methods, required_scope):
    if request.method not in allowed_methods:
        return None, None, _problem(request, "method_not_allowed", allow=", ".join(allowed_methods))

    if request.headers.get("Authorization") is not None:
        if (
            not secure_transport(request)
            or request.COOKIES.get("modora_session")
            or request.headers.get("Modora-Workspace") is not None
        ):
            return None, None, _problem(request, "permission_denied")
        match = BEARER.fullmatch(request.headers.get("Authorization", ""))
        if not match:
            return None, None, _bearer_unauthorized(request)
        try:
            credential = credential_authentication().authenticate_credential(
                match.group(1), source=source_address(request)
            )
        except CredentialAuthenticationRequired:
            return None, None, _bearer_unauthorized(request)
        except CredentialRateLimited as error:
            return None, None, _problem(request, "rate_limited", retry=error.retry_after)
        except CredentialUnavailable:
            return None, None, _problem(request, "service_unavailable")
        if required_scope not in credential.scopes:
            return None, None, _problem(request, "permission_denied")
        return BookingCredential(credential.credential_id), credential.workspace_id, None

    if request.method == "POST":
        csrf_rejected = CsrfViewMiddleware(lambda r: None).process_view(
            request, lambda r: None, (), {}
        )
        if csrf_rejected is not None:
            return None, None, csrf_rejected
    if not permitted(request):
        return None, None, _problem(request, "permission_denied")
    workspace_id, rejected = profile_scope(request)
    if rejected is not None:
        return None, None, rejected
    actor = BookingSession(
        token=request.COOKIES.get("modora_session"),
        source=source_address(request),
    )
    return actor, workspace_id, None


def _parse_grant_list_query(request):
    if set(request.GET) - _GRANT_QUERY_KEYS or any(
        len(request.GET.getlist(key)) != 1 for key in request.GET
    ):
        return None, _problem(request, "validation_error", fields=[("query", "invalid")])

    raw_limit = request.GET.get("limit", "25")
    if not _LIMIT_PATTERN.fullmatch(raw_limit) or not 1 <= int(raw_limit) <= 100:
        return None, _problem(request, "validation_error", fields=[("limit", "invalid")])
    limit = int(raw_limit)

    cursor = request.GET.get("cursor")
    if cursor is not None and (not isinstance(cursor, str) or len(cursor) > MAX_CURSOR_LENGTH):
        return None, _problem(request, "validation_error", fields=[("cursor", "invalid")])

    filters = {}
    allowed_values = {
        "direction": ("outgoing", "incoming"),
        "status": ("pending", "active", "revoked"),
        "subject_type": ("provider", "resource"),
    }
    for key, choices in allowed_values.items():
        if key in request.GET:
            value = request.GET[key]
            if value not in choices:
                return None, _problem(request, "validation_error", fields=[(key, "invalid")])
            filters[key] = value
    return (limit, cursor, filters), None


def _build_grant_page_link(request, limit, cursor, filters):
    if cursor is None:
        return None
    params = {"limit": limit, "cursor": cursor}
    for key in ("direction", "status", "subject_type"):
        if key in filters:
            params[key] = filters[key]
    return request.build_absolute_uri("/v1/free_busy_grants?" + urlencode(params))


def _parse_canonical_uuid(raw: str) -> UUID:
    parsed = UUID(raw)
    if str(parsed) != raw:
        raise ValueError
    return parsed


@csrf_exempt
def free_busy_grants_collection_endpoint(request):
    required_scope = READ_SCOPE if request.method == "GET" else WRITE_SCOPE
    actor, workspace_id, rejected = _authenticate(
        request, allowed_methods=("GET", "POST"), required_scope=required_scope
    )
    if rejected is not None:
        return rejected

    if request.method == "GET":
        rejected = _reject_body(request)
        if rejected is not None:
            return rejected
        query, rejected = _parse_grant_list_query(request)
        if rejected is not None:
            return rejected
        limit, cursor, filters = query
        try:
            page = free_busy_service().list_grants(
                actor,
                workspace_id,
                limit=limit,
                cursor=cursor,
                direction=filters.get("direction"),
                status=filters.get("status"),
                subject_type=filters.get("subject_type"),
            )
            return JsonResponse(
                page_envelope(
                    page.results,
                    _build_grant_page_link(request, limit, page.next, filters),
                    _build_grant_page_link(request, limit, page.previous, filters),
                )
            )
        except Exception as error:  # noqa: BLE001
            return _map_error(request, error)

    if request.GET:
        return _problem(request, "validation_error", fields=[("query", "invalid")])
    data, rejected = _parse_json_body(request)
    if rejected is not None:
        return rejected
    try:
        snapshot, replayed = free_busy_service().create_grant(
            actor,
            workspace_id,
            data,
            request.modora_request_id,
            idempotency_key=request.headers.get("Idempotency-Key"),
        )
        return _snapshot_response(snapshot, status=201, replayed=replayed)
    except Exception as error:  # noqa: BLE001
        return _map_error(request, error)


@csrf_exempt
def free_busy_grant_detail_endpoint(request, grant_id):
    actor, workspace_id, rejected = _authenticate(
        request, allowed_methods=("GET",), required_scope=READ_SCOPE
    )
    if rejected is not None:
        return rejected
    if request.GET:
        return _problem(request, "validation_error", fields=[("query", "invalid")])
    rejected = _reject_body(request)
    if rejected is not None:
        return rejected
    try:
        snapshot = free_busy_service().get_grant(actor, workspace_id, grant_id)
        return _snapshot_response(snapshot)
    except Exception as error:  # noqa: BLE001
        return _map_error(request, error)


@csrf_exempt
def free_busy_grant_action_endpoint(request, grant_id, action):
    actor, workspace_id, rejected = _authenticate(
        request, allowed_methods=("POST",), required_scope=WRITE_SCOPE
    )
    if rejected is not None:
        return rejected
    if request.GET:
        return _problem(request, "validation_error", fields=[("query", "invalid")])
    data, rejected = _parse_json_body(request, allow_empty=True)
    if rejected is not None:
        return rejected
    if data:
        return _problem(request, "validation_error", fields=[("body", "invalid")])
    try:
        service = free_busy_service()
        fn = service.accept_grant if action == "accept" else service.revoke_grant
        snapshot, replayed = fn(
            actor,
            workspace_id,
            grant_id,
            request.headers.get("If-Match"),
            request.modora_request_id,
            idempotency_key=request.headers.get("Idempotency-Key"),
        )
        return _snapshot_response(snapshot, status=200, replayed=replayed)
    except Exception as error:  # noqa: BLE001
        return _map_error(request, error)


@csrf_exempt
def cross_workspace_free_busy_endpoint(request):
    actor, workspace_id, rejected = _authenticate(
        request, allowed_methods=("GET",), required_scope=READ_SCOPE
    )
    if rejected is not None:
        return rejected
    rejected = _reject_body(request)
    if rejected is not None:
        return rejected
    if set(request.GET) != _FREE_BUSY_REQUIRED_KEYS or any(
        len(request.GET.getlist(key)) != 1 for key in request.GET
    ):
        return _problem(request, "validation_error", fields=[("query", "invalid")])
    try:
        grant_id = _parse_canonical_uuid(request.GET["grant_id"])
    except ValueError:
        return _problem(request, "validation_error", fields=[("grant_id", "invalid")])
    try:
        start_date = date.fromisoformat(request.GET["start_date"])
        end_date = date.fromisoformat(request.GET["end_date"])
    except ValueError:
        return _problem(request, "validation_error", fields=[("date_range", "invalid")])
    try:
        payload = free_busy_service().query_free_busy(
            actor,
            workspace_id,
            CrossWorkspaceFreeBusyQuery(
                grant_id=grant_id,
                start_date=start_date,
                end_date=end_date,
            ),
        )
        return JsonResponse(payload)
    except Exception as error:  # noqa: BLE001
        return _map_error(request, error)
