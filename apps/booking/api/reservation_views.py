import re
from datetime import datetime
from urllib.parse import urlencode
from uuid import UUID

from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt

from apps.booking.application.authority import BookingCredential, BookingNotFound, BookingSession
from apps.booking.application.availability import validate_resource_id_list
from apps.booking.application.calendar import InvalidCalendarCursor, InvalidCalendarQuery
from apps.booking.application.decisions import (
    InvalidAppointmentCursor,
    InvalidAppointmentFilter,
    InvalidAppointmentTransition,
)
from apps.booking.application.notifications import InvalidNotificationCursor
from apps.booking.application.reservations import (
    BookingConflict,
    InvalidReservationStart,
    ReservationCommand,
)
from apps.booking.bootstrap import (
    calendar_service,
    cancellation_service,
    decision_service,
    notification_history_service,
    outcome_service,
    reschedule_service,
    reservation_service,
)
from apps.catalog.api.provider_views import (
    _authenticate_bearer,
    _reject_empty_body_expected,
    _session_precheck,
)
from apps.catalog.api.serializers import _parse_json_body
from apps.catalog.api.transport import profile_problem
from apps.catalog.application.ports import RateLimited, Unavailable
from apps.identity.api.transport import source_address
from apps.identity.application.ports import AuthenticationRequired
from apps.integrations.application.credential_types import (
    CredentialAuthenticationRequired,
    CredentialPermissionDenied,
)
from apps.integrations.application.idempotency import (
    IdempotencyInProgress,
    IdempotencyKeyInvalid,
    IdempotencyKeyReused,
)
from apps.workspaces.application.ports import EntitlementRequired
from modora.api.pagination import page_envelope
from modora.api.transport import problem_response

_ID_FIELDS = ("service_id", "provider_id", "location_id", "customer_id")
_LIST_ID_FIELDS = (*_ID_FIELDS, "resource_id")
_LIST_FILTER_FIELDS = frozenset({*_LIST_ID_FIELDS, "status", "starts_from", "starts_to"})
_LIST_QUERY_FIELDS = _LIST_FILTER_FIELDS | {"limit", "cursor"}
_TIMESTAMP = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.(?P<fraction>[0-9]+))?"
    r"(?:Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])",
    re.ASCII,
)


def _parse_reservation_body(data):
    required = {*_ID_FIELDS, "starts_at"}
    if not isinstance(data, dict) or not required.issubset(data.keys()):
        raise ValueError("body")
    if data.keys() - (required | {"resource_ids"}):
        raise ValueError("body")
    identifiers = {}
    for field in _ID_FIELDS:
        raw = data[field]
        if not isinstance(raw, str):
            raise ValueError(field)
        try:
            value = UUID(raw)
        except ValueError as error:
            raise ValueError(field) from error
        if str(value) != raw:
            raise ValueError(field)
        identifiers[field] = value
    stamp = data["starts_at"]
    match = _TIMESTAMP.fullmatch(stamp) if isinstance(stamp, str) else None
    if match is None or (match.group("fraction") or "").strip("0"):
        raise ValueError("starts_at")
    try:
        starts_at = datetime.fromisoformat(stamp)
    except ValueError as error:
        raise ValueError("starts_at") from error
    resource_ids = validate_resource_id_list(data["resource_ids"]) if "resource_ids" in data else ()
    return ReservationCommand(**identifiers, starts_at=starts_at, resource_ids=resource_ids)


def _parse_list_query(query):
    for key in query:
        if key not in _LIST_QUERY_FIELDS or len(query.getlist(key)) != 1:
            raise ValueError("query")
    raw_limit = query.get("limit")
    if raw_limit is None:
        limit = 25
    else:
        if not raw_limit.isascii() or not raw_limit.isdigit():
            raise ValueError("limit")
        limit = int(raw_limit)
        if not 1 <= limit <= 100:
            raise ValueError("limit")
    cursor = query.get("cursor")
    if cursor is not None and (not cursor or len(cursor) > 1024):
        raise ValueError("cursor")
    filters = {"status": query.get("status")}
    for field in _LIST_ID_FIELDS:
        raw = query.get(field)
        if raw is None:
            filters[field] = None
        else:
            try:
                value = UUID(raw)
            except ValueError as error:
                raise ValueError(field) from error
            if str(value) != raw:
                raise ValueError(field)
            filters[field] = value
    for field in ("starts_from", "starts_to"):
        raw = query.get(field)
        if raw is None:
            filters[field] = None
        else:
            match = _TIMESTAMP.fullmatch(raw)
            if match is None or (match.group("fraction") or "").strip("0"):
                raise ValueError(field)
            try:
                filters[field] = datetime.fromisoformat(raw)
            except ValueError as error:
                raise ValueError(field) from error
    raw_filters = {k: query.get(k) for k in _LIST_FILTER_FIELDS if query.get(k) is not None}
    return limit, cursor, filters, raw_filters


def _appointment_page_link(request, path, limit, cursor, raw_filters):
    if cursor is None:
        return None
    params = {**raw_filters, "limit": limit, "cursor": cursor}
    return request.build_absolute_uri(f"{path}?{urlencode(params)}")


def _reservation_problem(request, code, **kwargs):
    messages = {
        "not_found": (404, "Appointment record not found.", "تعذّر العثور على سجل الموعد."),
        "booking_conflict": (
            409,
            "This appointment time or selected resource is no longer available.",
            "هذا الوقت أو المورد المحدد لم يعد متاحاً لحجز الموعد.",
        ),
        "invalid_state_transition": (
            409,
            "This appointment can no longer be updated.",
            "لم يعد بالإمكان تحديث حالة هذا الموعد.",
        ),
    }
    if code in messages:
        return problem_response(request, code, *messages[code])
    return profile_problem(request, code, **kwargs)


def _resolve_actor(request, *, allowed_methods, required_scope):
    if request.headers.get("Authorization") is not None:
        credential, rejected = _authenticate_bearer(
            request,
            required_scope=required_scope,
            problem_fn=_reservation_problem,
        )
        if rejected is not None:
            return None, None, rejected
        return BookingCredential(credential.credential_id), credential.workspace_id, None
    workspace_id, rejected = _session_precheck(
        request, allowed_methods=allowed_methods, problem_fn=_reservation_problem
    )
    if rejected is not None:
        return None, None, rejected
    actor = BookingSession(request.COOKIES.get("modora_session"), source_address(request))
    return actor, workspace_id, None


def _map_reservation_error(request, error):
    if isinstance(error, BookingNotFound):
        return _reservation_problem(request, "not_found")
    if isinstance(error, BookingConflict):
        return _reservation_problem(request, "booking_conflict")
    if isinstance(error, InvalidAppointmentTransition):
        return _reservation_problem(request, "invalid_state_transition")
    if isinstance(error, InvalidReservationStart):
        return _reservation_problem(request, "validation_error", fields=[("starts_at", "invalid")])
    if isinstance(error, InvalidAppointmentCursor):
        return _reservation_problem(request, "validation_error", fields=[("cursor", "invalid")])
    if isinstance(error, InvalidAppointmentFilter):
        return _reservation_problem(
            request, "validation_error", fields=[(str(error) or "status", "invalid")]
        )
    if isinstance(error, InvalidCalendarQuery):
        return _reservation_problem(
            request, "validation_error", fields=[(str(error) or "starts_range", "invalid")]
        )
    if isinstance(error, InvalidCalendarCursor):
        return _reservation_problem(request, "validation_error", fields=[("cursor", "invalid")])
    if isinstance(error, InvalidNotificationCursor):
        return _reservation_problem(request, "validation_error", fields=[("cursor", "invalid")])
    if isinstance(error, IdempotencyKeyInvalid):
        return _reservation_problem(
            request, "validation_error", fields=[("idempotency_key", "invalid")]
        )
    if isinstance(error, IdempotencyKeyReused):
        return _reservation_problem(request, "idempotency_key_reused")
    if isinstance(error, IdempotencyInProgress):
        return _reservation_problem(request, "idempotency_in_progress", retry=1)
    if isinstance(error, AuthenticationRequired):
        return _reservation_problem(request, "authentication_required")
    if isinstance(error, CredentialAuthenticationRequired):
        response = _reservation_problem(request, "authentication_required")
        response["WWW-Authenticate"] = "Bearer"
        return response
    if isinstance(error, CredentialPermissionDenied):
        return _reservation_problem(request, "permission_denied")
    if isinstance(error, EntitlementRequired):
        return _reservation_problem(request, "entitlement_required")
    if isinstance(error, RateLimited):
        return _reservation_problem(request, "rate_limited", retry=error.retry_after)
    if isinstance(error, Unavailable):
        return _reservation_problem(request, "service_unavailable", retry=error.retry_after)
    raise error


_HANDLED_ERRORS = (
    BookingNotFound,
    BookingConflict,
    InvalidAppointmentTransition,
    InvalidReservationStart,
    InvalidAppointmentCursor,
    InvalidAppointmentFilter,
    InvalidCalendarCursor,
    InvalidCalendarQuery,
    InvalidNotificationCursor,
    IdempotencyKeyInvalid,
    IdempotencyKeyReused,
    IdempotencyInProgress,
    AuthenticationRequired,
    CredentialAuthenticationRequired,
    CredentialPermissionDenied,
    EntitlementRequired,
    RateLimited,
    Unavailable,
)


@csrf_exempt
def reservation_endpoint(request, appointment_id=None):
    if appointment_id is None:
        if request.method not in ("GET", "POST"):
            return _reservation_problem(request, "method_not_allowed", allow="GET, POST")
        creating = request.method == "POST"
        required_scope = "appointments:write" if creating else "appointments:read"
        allowed_methods = ("GET", "POST")
    else:
        if request.method != "GET":
            return _reservation_problem(request, "method_not_allowed", allow="GET")
        creating = False
        required_scope = "appointments:read"
        allowed_methods = ("GET",)

    actor, workspace_id, rejected = _resolve_actor(
        request, allowed_methods=allowed_methods, required_scope=required_scope
    )
    if rejected is not None:
        return rejected

    if appointment_id is None and not creating:
        rejected = _reject_empty_body_expected(request, _reservation_problem)
        if rejected is not None:
            return rejected
        try:
            limit, cursor, filters, raw_filters = _parse_list_query(request.GET)
        except ValueError as error:
            return _reservation_problem(
                request, "validation_error", fields=[(str(error), "invalid")]
            )
        try:
            results, next_cursor, previous_cursor = decision_service().list_appointments(
                actor, workspace_id, limit=limit, cursor=cursor, **filters
            )
        except _HANDLED_ERRORS as error:
            return _map_reservation_error(request, error)
        return JsonResponse(
            page_envelope(
                results,
                _appointment_page_link(
                    request, "/v1/appointments", limit, next_cursor, raw_filters
                ),
                _appointment_page_link(
                    request, "/v1/appointments", limit, previous_cursor, raw_filters
                ),
            )
        )

    if request.GET:
        return _reservation_problem(request, "validation_error", fields=[("query", "invalid")])

    service = reservation_service()
    try:
        if creating:
            key = request.headers.get("Idempotency-Key")
            if key is None:
                return _reservation_problem(
                    request, "validation_error", fields=[("idempotency_key", "required")]
                )
            data, rejected = _parse_json_body(request, _reservation_problem)
            if rejected is not None:
                return rejected
            try:
                command = _parse_reservation_body(data)
            except ValueError as error:
                return _reservation_problem(
                    request, "validation_error", fields=[(str(error), "invalid")]
                )
            outcome = service.create(actor, workspace_id, command, request.modora_request_id, key)
            snapshot = outcome.body
            response = JsonResponse(snapshot, status=outcome.status)
            response["Location"] = f"/v1/appointments/{snapshot['id']}"
            if outcome.replayed:
                response["Idempotent-Replayed"] = "true"
        else:
            rejected = _reject_empty_body_expected(request, _reservation_problem)
            if rejected is not None:
                return rejected
            snapshot = service.detail(actor, workspace_id, appointment_id)
            response = JsonResponse(snapshot)
    except _HANDLED_ERRORS as error:
        return _map_reservation_error(request, error)
    response["ETag"] = f'"v{snapshot["version"]}"'
    return response


@csrf_exempt
def decision_endpoint(request, appointment_id, *, decision):
    if request.method != "POST":
        return _reservation_problem(request, "method_not_allowed", allow="POST")
    actor, workspace_id, rejected = _resolve_actor(
        request, allowed_methods=("POST",), required_scope="appointments:write"
    )
    if rejected is not None:
        return rejected
    if request.GET:
        return _reservation_problem(request, "validation_error", fields=[("query", "invalid")])
    rejected = _reject_empty_body_expected(request, _reservation_problem)
    if rejected is not None:
        return rejected
    key = request.headers.get("Idempotency-Key")
    try:
        outcome = decision_service().decide(
            actor,
            workspace_id,
            appointment_id,
            decision,
            request.modora_request_id,
            idempotency_key=key,
        )
    except _HANDLED_ERRORS as error:
        return _map_reservation_error(request, error)
    snapshot = outcome.body
    response = JsonResponse(snapshot, status=outcome.status)
    response["ETag"] = f'"v{snapshot["version"]}"'
    if outcome.replayed:
        response["Idempotent-Replayed"] = "true"
    return response


@csrf_exempt
def cancel_endpoint(request, appointment_id):
    if request.method != "POST":
        return _reservation_problem(request, "method_not_allowed", allow="POST")
    actor, workspace_id, rejected = _resolve_actor(
        request, allowed_methods=("POST",), required_scope="appointments:write"
    )
    if rejected is not None:
        return rejected
    if request.GET:
        return _reservation_problem(request, "validation_error", fields=[("query", "invalid")])
    rejected = _reject_empty_body_expected(request, _reservation_problem)
    if rejected is not None:
        return rejected
    key = request.headers.get("Idempotency-Key")
    try:
        outcome = cancellation_service().cancel(
            actor,
            workspace_id,
            appointment_id,
            request.modora_request_id,
            idempotency_key=key,
        )
    except _HANDLED_ERRORS as error:
        return _map_reservation_error(request, error)
    snapshot = outcome.body
    response = JsonResponse(snapshot, status=outcome.status)
    response["ETag"] = f'"v{snapshot["version"]}"'
    if outcome.replayed:
        response["Idempotent-Replayed"] = "true"
    return response


def _parse_reschedule_body(data):
    if (
        not isinstance(data, dict)
        or "starts_at" not in data
        or (data.keys() - {"starts_at", "resource_ids"})
    ):
        raise ValueError("body")
    stamp = data["starts_at"]
    match = _TIMESTAMP.fullmatch(stamp) if isinstance(stamp, str) else None
    if match is None or (match.group("fraction") or "").strip("0"):
        raise ValueError("starts_at")
    try:
        starts_at = datetime.fromisoformat(stamp)
    except ValueError as error:
        raise ValueError("starts_at") from error
    resource_ids = (
        validate_resource_id_list(data["resource_ids"]) if "resource_ids" in data else None
    )
    return starts_at, resource_ids


@csrf_exempt
def reschedule_endpoint(request, appointment_id):
    if request.method != "POST":
        return _reservation_problem(request, "method_not_allowed", allow="POST")
    actor, workspace_id, rejected = _resolve_actor(
        request, allowed_methods=("POST",), required_scope="appointments:write"
    )
    if rejected is not None:
        return rejected
    if request.GET:
        return _reservation_problem(request, "validation_error", fields=[("query", "invalid")])
    data, rejected = _parse_json_body(request, _reservation_problem)
    if rejected is not None:
        return rejected
    try:
        starts_at, resource_ids = _parse_reschedule_body(data)
    except ValueError as error:
        return _reservation_problem(request, "validation_error", fields=[(str(error), "invalid")])
    key = request.headers.get("Idempotency-Key")
    try:
        outcome = reschedule_service().reschedule(
            actor,
            workspace_id,
            appointment_id,
            starts_at,
            request.modora_request_id,
            idempotency_key=key,
            resource_ids=resource_ids,
        )
    except _HANDLED_ERRORS as error:
        return _map_reservation_error(request, error)
    snapshot = outcome.body
    response = JsonResponse(snapshot, status=outcome.status)
    response["ETag"] = f'"v{snapshot["version"]}"'
    if outcome.replayed:
        response["Idempotent-Replayed"] = "true"
    return response


@csrf_exempt
def outcome_endpoint(request, appointment_id, *, action):
    if request.method != "POST":
        return _reservation_problem(request, "method_not_allowed", allow="POST")
    actor, workspace_id, rejected = _resolve_actor(
        request, allowed_methods=("POST",), required_scope="appointments:write"
    )
    if rejected is not None:
        return rejected
    if request.GET:
        return _reservation_problem(request, "validation_error", fields=[("query", "invalid")])
    rejected = _reject_empty_body_expected(request, _reservation_problem)
    if rejected is not None:
        return rejected
    key = request.headers.get("Idempotency-Key")
    try:
        outcome = outcome_service().record_outcome(
            actor,
            workspace_id,
            appointment_id,
            action,
            request.modora_request_id,
            idempotency_key=key,
        )
    except _HANDLED_ERRORS as error:
        return _map_reservation_error(request, error)
    snapshot = outcome.body
    response = JsonResponse(snapshot, status=outcome.status)
    response["ETag"] = f'"v{snapshot["version"]}"'
    if outcome.replayed:
        response["Idempotent-Replayed"] = "true"
    return response


@csrf_exempt
def calendar_endpoint(request):
    if request.method != "GET":
        return _reservation_problem(request, "method_not_allowed", allow="GET")
    actor, workspace_id, rejected = _resolve_actor(
        request, allowed_methods=("GET",), required_scope="appointments:read"
    )
    if rejected is not None:
        return rejected
    rejected = _reject_empty_body_expected(request, _reservation_problem)
    if rejected is not None:
        return rejected
    try:
        limit, cursor, filters, raw_filters = _parse_list_query(request.GET)
    except ValueError as error:
        return _reservation_problem(request, "validation_error", fields=[(str(error), "invalid")])
    try:
        results, next_cursor, previous_cursor = calendar_service().calendar(
            actor, workspace_id, limit=limit, cursor=cursor, **filters
        )
    except _HANDLED_ERRORS as error:
        return _map_reservation_error(request, error)
    return JsonResponse(
        page_envelope(
            results,
            _appointment_page_link(
                request, "/v1/appointment_calendar", limit, next_cursor, raw_filters
            ),
            _appointment_page_link(
                request, "/v1/appointment_calendar", limit, previous_cursor, raw_filters
            ),
        )
    )


@csrf_exempt
def appointment_notifications_endpoint(request, appointment_id):
    if request.method != "GET":
        return _reservation_problem(request, "method_not_allowed", allow="GET")
    actor, workspace_id, rejected = _resolve_actor(
        request, allowed_methods=("GET",), required_scope="appointments:read"
    )
    if rejected is not None:
        return rejected
    rejected = _reject_empty_body_expected(request, _reservation_problem)
    if rejected is not None:
        return rejected
    for key in request.GET:
        if key not in ("limit", "cursor") or len(request.GET.getlist(key)) != 1:
            return _reservation_problem(request, "validation_error", fields=[("query", "invalid")])
    raw_limit = request.GET.get("limit")
    if raw_limit is None:
        limit = 25
    else:
        if not raw_limit.isascii() or not raw_limit.isdigit():
            return _reservation_problem(request, "validation_error", fields=[("limit", "invalid")])
        limit = int(raw_limit)
        if not 1 <= limit <= 100:
            return _reservation_problem(request, "validation_error", fields=[("limit", "invalid")])
    cursor = request.GET.get("cursor")
    if cursor is not None and (not cursor or len(cursor) > 1024):
        return _reservation_problem(request, "validation_error", fields=[("cursor", "invalid")])
    try:
        results, next_cursor, previous_cursor = notification_history_service().list_for_appointment(
            actor, workspace_id, appointment_id, limit=limit, cursor=cursor
        )
    except _HANDLED_ERRORS as error:
        return _map_reservation_error(request, error)
    path = f"/v1/appointments/{appointment_id}/notifications"
    return JsonResponse(
        page_envelope(
            results,
            _appointment_page_link(request, path, limit, next_cursor, {}),
            _appointment_page_link(request, path, limit, previous_cursor, {}),
        )
    )
