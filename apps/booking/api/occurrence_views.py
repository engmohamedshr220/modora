"""Thin HTTP transport views for capacity Occurrence endpoints (P8.01)."""

from __future__ import annotations

import json
import re
from urllib.parse import urlencode

from django.core.exceptions import RequestDataTooBig
from django.http import JsonResponse
from django.middleware.csrf import CsrfViewMiddleware
from django.views.decorators.csrf import csrf_exempt

from apps.booking.application.occurrences import (
    OccurrenceConflict,
    OccurrenceEntitlementRequired,
    OccurrenceNotFound,
    OccurrencePreconditionRequired,
    OccurrenceStateConflict,
    OccurrenceValidation,
    StaleOccurrence,
)
from apps.booking.bootstrap import occurrence_service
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
from modora.api.pagination import page_envelope
from modora.api.transport import problem_response

READ_SCOPE = "capacity:read"
WRITE_SCOPE = "capacity:write"
MAX_BODY_BYTES = 8192
MAX_CURSOR_LENGTH = 1024
LIMIT_PATTERN = re.compile(r"[0-9]{1,3}", re.ASCII)
ALLOWED_QUERY_KEYS = frozenset(
    {
        "limit",
        "cursor",
        "service_id",
        "location_id",
        "provider_id",
        "status",
        "branch_id",
        "department_id",
        "starts_from",
        "starts_to",
    }
)
FILTER_KEYS = (
    "service_id",
    "location_id",
    "provider_id",
    "status",
    "branch_id",
    "department_id",
    "starts_from",
    "starts_to",
)

PROBLEMS = {
    "validation_error": (400, "Check the submitted fields.", "تحقق من الحقول المدخلة."),
    "authentication_required": (401, "Please sign in again.", "يرجى تسجيل الدخول مجدداً."),
    "permission_denied": (403, "This request is not permitted.", "هذا الطلب غير مسموح."),
    "entitlement_required": (
        403,
        "This module is not enabled for the workspace.",
        "هذه الوحدة غير مفعلة لمساحة العمل.",
    ),
    "not_found": (404, "Capacity occurrence not found.", "الجلسة المجدولة غير موجودة."),
    "method_not_allowed": (405, "This method is not allowed.", "طريقة الطلب غير مسموحة."),
    "conflict": (
        409,
        "This occurrence conflicts with an existing code or reserved seat count.",
        "تتعارض هذه الجلسة مع رمز موجود أو مع عدد المقاعد المحجوزة.",
    ),
    "invalid_state_transition": (
        409,
        "This occurrence cannot transition from its current status.",
        "لا يمكن تغيير حالة هذه الجلسة من حالتها الحالية.",
    ),
    "idempotency_key_reused": (
        409,
        "This attempt has different details.",
        "تختلف تفاصيل هذه المحاولة.",
    ),
    "idempotency_in_progress": (409, "This attempt is in progress.", "هذه المحاولة قيد التنفيذ."),
    "precondition_failed": (
        412,
        "Reload and review the latest occurrence.",
        "أعد تحميل الجلسة الأخيرة وراجعها.",
    ),
    "payload_too_large": (413, "The request is too large.", "حجم الطلب كبير جداً."),
    "unsupported_media_type": (415, "Send JSON for this action.", "أرسل الطلب بصيغة JSON."),
    "precondition_required": (
        428,
        "Read the current occurrence and retry with its ETag.",
        "اقرأ الجلسة الحالية وأعد المحاولة باستخدام وسمها.",
    ),
    "rate_limited": (429, "Please wait before trying again.", "يرجى الانتظار قبل المحاولة مجدداً."),
    "service_unavailable": (
        503,
        "Booking service is temporarily unavailable.",
        "خدمة الحجز غير متاحة مؤقتاً.",
    ),
    "internal_error": (500, "An unexpected error occurred.", "حدث خطأ غير متوقع."),
}

FIELDS = {
    "required": ("This field is required.", "هذا الحقل مطلوب."),
    "invalid": ("Enter a valid value.", "أدخل قيمة صالحة."),
    "invalid_length": (
        "This value exceeds the maximum length.",
        "تجاوزت هذه القيمة الحد الأقصى للطول.",
    ),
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
    if isinstance(error, OccurrenceEntitlementRequired):
        return _problem(request, "entitlement_required")
    if isinstance(error, OccurrenceNotFound):
        return _problem(request, "not_found")
    if isinstance(error, OccurrenceValidation):
        return _problem(request, "validation_error", fields=error.errors)
    if isinstance(error, OccurrenceConflict):
        return _problem(request, "conflict")
    if isinstance(error, OccurrenceStateConflict):
        return _problem(request, "invalid_state_transition")
    if isinstance(error, OccurrencePreconditionRequired):
        return _problem(request, "precondition_required")
    if isinstance(error, StaleOccurrence):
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


def _reject_get_body(request):
    try:
        if int(request.META.get("CONTENT_LENGTH") or 0) or request.read(1):
            return _problem(request, "validation_error", fields=[("body", "invalid")])
    except (ValueError, RequestDataTooBig):
        return _problem(request, "validation_error", fields=[("body", "invalid")])
    return None


def _parse_json_body(request):
    if request.content_type != "application/json":
        return None, _problem(request, "unsupported_media_type")
    try:
        length = int(request.META.get("CONTENT_LENGTH") or 0)
        if length < 0:
            return None, _problem(request, "validation_error", fields=[("body", "invalid")])
        if length > MAX_BODY_BYTES:
            return None, _problem(request, "payload_too_large")
        body = request.read(MAX_BODY_BYTES + 1)
        if len(body) > MAX_BODY_BYTES:
            return None, _problem(request, "payload_too_large")
        data = json.loads(body.decode("utf-8"), object_pairs_hook=unique_object)
    except (ValueError, UnicodeError, RequestDataTooBig):
        return None, _problem(request, "validation_error", fields=[("body", "invalid")])
    return data, None


def _parse_list_query(request):
    if set(request.GET) - ALLOWED_QUERY_KEYS or any(
        len(request.GET.getlist(key)) != 1 for key in request.GET
    ):
        return None, _problem(request, "validation_error", fields=[("query", "invalid")])
    raw_limit = request.GET.get("limit", "25")
    if not LIMIT_PATTERN.fullmatch(raw_limit) or not 1 <= int(raw_limit) <= 100:
        return None, _problem(request, "validation_error", fields=[("limit", "invalid")])
    cursor = request.GET.get("cursor")
    if cursor is not None and len(cursor) > MAX_CURSOR_LENGTH:
        return None, _problem(request, "validation_error", fields=[("cursor", "invalid")])
    filters = {key: request.GET[key] for key in FILTER_KEYS if key in request.GET}
    return (int(raw_limit), cursor, filters), None


def _build_page_link(request, limit, cursor, filters):
    if cursor is None:
        return None
    params = {"limit": limit, "cursor": cursor}
    for key in FILTER_KEYS:
        if key in filters and filters[key] is not None:
            params[key] = filters[key]
    return request.build_absolute_uri("/v1/occurrences?" + urlencode(params))


def _idempotency_key(request):
    raw = request.headers.get("Idempotency-Key")
    if raw is None:
        return None, None
    if len(raw) > 255:
        return None, _problem(request, "validation_error", fields=[("idempotency_key", "invalid")])
    return raw, None


def _authenticate_actor(request, *, allowed_methods, required_scope):
    from apps.booking.application.authority import BookingCredential, BookingSession

    if request.method not in allowed_methods:
        return None, None, _problem(request, "method_not_allowed", allow=", ".join(allowed_methods))

    is_bearer = request.headers.get("Authorization") is not None
    if is_bearer:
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

    if request.method in ("POST", "PATCH"):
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
    actor = BookingSession(request.COOKIES.get("modora_session"), source_address(request))
    return actor, workspace_id, None


@csrf_exempt
def occurrences_collection_endpoint(request):
    if request.method not in ("GET", "POST"):
        return _problem(request, "method_not_allowed", allow="GET, POST")

    required_scope = READ_SCOPE if request.method == "GET" else WRITE_SCOPE
    actor, workspace_id, rejected = _authenticate_actor(
        request, allowed_methods=("GET", "POST"), required_scope=required_scope
    )
    if rejected is not None:
        return rejected

    if request.method == "GET":
        rejected = _reject_get_body(request)
        if rejected is not None:
            return rejected
        query, rejected = _parse_list_query(request)
        if rejected is not None:
            return rejected
        limit, cursor, filters = query
        try:
            page = occurrence_service().list(
                actor, workspace_id, limit=limit, cursor=cursor, filters=filters
            )
            return JsonResponse(
                page_envelope(
                    page.results,
                    _build_page_link(request, limit, page.next, filters),
                    _build_page_link(request, limit, page.previous, filters),
                )
            )
        except Exception as error:  # noqa: BLE001
            return _map_error(request, error)

    if request.GET:
        return _problem(request, "validation_error", fields=[("query", "invalid")])
    data, rejected = _parse_json_body(request)
    if rejected is not None:
        return rejected
    idem_key, rejected = _idempotency_key(request)
    if rejected is not None:
        return rejected
    try:
        snapshot, replayed = occurrence_service().create(
            actor,
            workspace_id,
            data,
            request.modora_request_id,
            idempotency_key=idem_key,
        )
        return _snapshot_response(snapshot, status=201, replayed=replayed)
    except Exception as error:  # noqa: BLE001
        return _map_error(request, error)


@csrf_exempt
def occurrence_detail_endpoint(request, occurrence_id):
    if request.method not in ("GET", "PATCH"):
        return _problem(request, "method_not_allowed", allow="GET, PATCH")

    required_scope = READ_SCOPE if request.method == "GET" else WRITE_SCOPE
    actor, workspace_id, rejected = _authenticate_actor(
        request, allowed_methods=("GET", "PATCH"), required_scope=required_scope
    )
    if rejected is not None:
        return rejected

    if request.method == "GET":
        if request.GET:
            return _problem(request, "validation_error", fields=[("query", "invalid")])
        rejected = _reject_get_body(request)
        if rejected is not None:
            return rejected
        try:
            snapshot = occurrence_service().read(actor, workspace_id, occurrence_id)
            return _snapshot_response(snapshot, status=200)
        except Exception as error:  # noqa: BLE001
            return _map_error(request, error)

    if request.GET:
        return _problem(request, "validation_error", fields=[("query", "invalid")])
    data, rejected = _parse_json_body(request)
    if rejected is not None:
        return rejected
    idem_key, rejected = _idempotency_key(request)
    if rejected is not None:
        return rejected
    expected_etag = request.headers.get("If-Match")
    try:
        snapshot, replayed = occurrence_service().update(
            actor,
            workspace_id,
            occurrence_id,
            data,
            expected_etag,
            request.modora_request_id,
            idempotency_key=idem_key,
        )
        return _snapshot_response(snapshot, status=200, replayed=replayed)
    except Exception as error:  # noqa: BLE001
        return _map_error(request, error)


@csrf_exempt
def occurrence_action_endpoint(request, occurrence_id, action):
    if request.method != "POST":
        return _problem(request, "method_not_allowed", allow="POST")

    actor, workspace_id, rejected = _authenticate_actor(
        request, allowed_methods=("POST",), required_scope=WRITE_SCOPE
    )
    if rejected is not None:
        return rejected

    if request.GET:
        return _problem(request, "validation_error", fields=[("query", "invalid")])
    data, rejected = _parse_json_body(request)
    if rejected is not None:
        return rejected
    if not isinstance(data, dict) or data:
        return _problem(request, "validation_error", fields=[("body", "invalid")])
    idem_key, rejected = _idempotency_key(request)
    if rejected is not None:
        return rejected
    expected_etag = request.headers.get("If-Match")
    try:
        snapshot, replayed = occurrence_service().transition(
            actor,
            workspace_id,
            occurrence_id,
            action,
            request.modora_request_id,
            expected_etag=expected_etag,
            idempotency_key=idem_key,
        )
        return _snapshot_response(snapshot, status=200, replayed=replayed)
    except Exception as error:  # noqa: BLE001
        return _map_error(request, error)
