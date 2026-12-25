from datetime import datetime
from uuid import UUID

from django.http import JsonResponse
from django.views.decorators.debug import sensitive_variables

from apps.booking.api.availability_views import _parse_availability
from apps.booking.api.reservation_views import _TIMESTAMP, _reservation_problem
from apps.booking.application.authority import BookingNotFound
from apps.booking.application.cancellations import PublicCancelCommand
from apps.booking.application.decisions import InvalidAppointmentTransition
from apps.booking.application.public_booking import (
    BookingIdentityUnavailable,
    InvalidPublicBooking,
    PublicReservationCommand,
)
from apps.booking.application.rescheduling import PublicRescheduleCommand
from apps.booking.application.reservations import BookingConflict, InvalidReservationStart
from apps.booking.bootstrap import (
    public_booking_service,
    public_cancellation_service,
    public_reschedule_service,
)
from apps.catalog.api.provider_views import _reject_empty_body_expected
from apps.catalog.api.serializers import _parse_json_body
from apps.catalog.api.transport import profile_problem
from apps.catalog.application.ports import RateLimited, Unavailable
from apps.identity.api.session_transport import permitted
from apps.identity.api.transport import source_address
from apps.identity.application.ports import AuthenticationRequired, DependencyUnavailable
from apps.integrations.application.idempotency import (
    IdempotencyInProgress,
    IdempotencyKeyInvalid,
    IdempotencyKeyReused,
)
from modora.api.transport import problem_response

_OFFERING_FIELDS = ("service_id", "provider_id", "location_id")
_REQUIRED_FIELDS = {*_OFFERING_FIELDS, "starts_at", "identity", "full_name"}
_GUEST_FIELDS = {"email", "management_code"}


def _public_problem(request, code, **kwargs):
    if code == "not_found":
        return problem_response(
            request, code, 404, "Public booking is unavailable.", "الحجز العام غير متاح."
        )
    if code == "booking_identity_unavailable":
        return problem_response(
            request,
            code,
            409,
            "Booking with this account is unavailable.",
            "الحجز باستخدام هذا الحساب غير متاح.",
        )
    if code == "service_unavailable":
        return problem_response(
            request,
            code,
            503,
            "Booking is temporarily unavailable.",
            "الحجز غير متاح مؤقتًا.",
            **kwargs,
        )
    if code == "booking_conflict":
        return _reservation_problem(request, code)
    return profile_problem(request, code, **kwargs)


@sensitive_variables("data")
def _parse_command(data):
    keys = data.keys()
    if not _REQUIRED_FIELDS.issubset(keys):
        raise ValueError("body")
    identity = data["identity"]
    if not isinstance(identity, str) or identity not in ("guest", "account"):
        raise ValueError("identity")
    expected_fields = _REQUIRED_FIELDS | _GUEST_FIELDS if identity == "guest" else _REQUIRED_FIELDS
    if keys - expected_fields:
        raise ValueError("body")
    identifiers = {}
    for field in _OFFERING_FIELDS:
        raw = data[field]
        if not isinstance(raw, str):
            raise ValueError(field)
        try:
            value = UUID(raw)
        except ValueError as error:
            raise ValueError(field) from error
        if raw != str(value):
            raise ValueError(field)
        identifiers[field] = value
    stamp = data["starts_at"]
    match = _TIMESTAMP.fullmatch(stamp) if isinstance(stamp, str) else None
    if not match or (match.group("fraction") or "").strip("0"):
        raise ValueError("starts_at")
    try:
        starts_at = datetime.fromisoformat(stamp)
    except ValueError as error:
        raise ValueError("starts_at") from error
    return PublicReservationCommand(
        **identifiers,
        starts_at=starts_at,
        identity=identity,
        full_name=data["full_name"],
        email=data.get("email"),
        management_code=data.get("management_code"),
    )


@sensitive_variables("data", "command")
def _create(request, slug, service, source):
    if request.GET:
        return _public_problem(request, "validation_error", fields=[("query", "invalid")])
    key = request.headers.get("Idempotency-Key")
    if key is None:
        return _public_problem(
            request, "validation_error", fields=[("idempotency_key", "required")]
        )
    data, rejected = _parse_json_body(request, _public_problem)
    if rejected is not None:
        return rejected
    try:
        command = _parse_command(data)
    except ValueError as error:
        return _public_problem(request, "validation_error", fields=[(str(error), "invalid")])
    outcome = service.create(
        slug, source, request.COOKIES.get("modora_session"), command, request.modora_request_id, key
    )
    response = JsonResponse(outcome.body, status=outcome.status)
    if outcome.replayed:
        response["Idempotent-Replayed"] = "true"
    return response


def public_booking_endpoint(request, slug, *, operation):
    method = "POST" if operation == "create" else "GET"
    if request.method != method:
        return _public_problem(request, "method_not_allowed", allow=method)
    if (
        request.headers.get("Authorization") is not None
        or request.headers.get("Modora-Workspace") is not None
        or (method == "POST" and not permitted(request))
    ):
        return _public_problem(request, "permission_denied")
    service = public_booking_service()
    try:
        source = source_address(request)
        if operation == "create":
            return _create(request, slug, service, source)
        rejected = _reject_empty_body_expected(request, _public_problem)
        if rejected is not None:
            return rejected
        if operation == "configuration":
            if request.GET:
                return _public_problem(request, "validation_error", fields=[("query", "invalid")])
            return JsonResponse(service.configuration(slug, source))
        try:
            query = _parse_availability(request.GET)
        except ValueError as error:
            return _public_problem(request, "validation_error", fields=[(str(error), "invalid")])
        return JsonResponse(service.availability(slug, source, query))
    except BookingNotFound:
        return _public_problem(request, "not_found")
    except BookingConflict:
        return _public_problem(request, "booking_conflict")
    except BookingIdentityUnavailable:
        return _public_problem(request, "booking_identity_unavailable")
    except InvalidReservationStart:
        return _public_problem(request, "validation_error", fields=[("starts_at", "invalid")])
    except InvalidPublicBooking as error:
        return _public_problem(request, "validation_error", fields=[(str(error), "invalid")])
    except IdempotencyKeyInvalid:
        return _public_problem(request, "validation_error", fields=[("idempotency_key", "invalid")])
    except IdempotencyKeyReused:
        return _public_problem(request, "idempotency_key_reused")
    except IdempotencyInProgress:
        return _public_problem(request, "idempotency_in_progress", retry=1)
    except AuthenticationRequired:
        return _public_problem(request, "authentication_required")
    except RateLimited as error:
        return _public_problem(request, "rate_limited", retry=error.retry_after)
    except DependencyUnavailable:
        return _public_problem(request, "service_unavailable")
    except Unavailable as error:
        return _public_problem(request, "service_unavailable", retry=error.retry_after)


@sensitive_variables("data")
def _parse_public_reschedule_command(data):
    required = {"starts_at", "identity"}
    if not required.issubset(data.keys()):
        raise ValueError("body")
    identity = data["identity"]
    if not isinstance(identity, str) or identity not in ("guest", "account"):
        raise ValueError("identity")
    expected = required | {"management_code"} if identity == "guest" else required
    if data.keys() - expected:
        raise ValueError("body")
    stamp = data["starts_at"]
    match = _TIMESTAMP.fullmatch(stamp) if isinstance(stamp, str) else None
    if not match or (match.group("fraction") or "").strip("0"):
        raise ValueError("starts_at")
    try:
        starts_at = datetime.fromisoformat(stamp)
    except ValueError as error:
        raise ValueError("starts_at") from error
    return PublicRescheduleCommand(
        starts_at=starts_at,
        identity=identity,
        management_code=data.get("management_code"),
    )


@sensitive_variables("data", "command")
def public_reschedule_endpoint(request, slug, appointment_id):
    if request.method != "POST":
        return _public_problem(request, "method_not_allowed", allow="POST")
    if (
        request.headers.get("Authorization") is not None
        or request.headers.get("Modora-Workspace") is not None
        or not permitted(request)
    ):
        return _public_problem(request, "permission_denied")
    if request.GET:
        return _public_problem(request, "validation_error", fields=[("query", "invalid")])
    key = request.headers.get("Idempotency-Key")
    if key is None:
        return _public_problem(
            request, "validation_error", fields=[("idempotency_key", "required")]
        )
    data, rejected = _parse_json_body(request, _public_problem)
    if rejected is not None:
        return rejected
    try:
        command = _parse_public_reschedule_command(data)
    except ValueError as error:
        return _public_problem(request, "validation_error", fields=[(str(error), "invalid")])
    try:
        outcome = public_reschedule_service().reschedule(
            slug,
            source_address(request),
            request.COOKIES.get("modora_session"),
            appointment_id,
            command,
            request.modora_request_id,
            key,
        )
    except BookingNotFound:
        return _public_problem(request, "not_found")
    except BookingConflict:
        return _public_problem(request, "booking_conflict")
    except InvalidAppointmentTransition:
        return _reservation_problem(request, "invalid_state_transition")
    except InvalidReservationStart:
        return _public_problem(request, "validation_error", fields=[("starts_at", "invalid")])
    except InvalidPublicBooking as error:
        return _public_problem(request, "validation_error", fields=[(str(error), "invalid")])
    except IdempotencyKeyInvalid:
        return _public_problem(request, "validation_error", fields=[("idempotency_key", "invalid")])
    except IdempotencyKeyReused:
        return _public_problem(request, "idempotency_key_reused")
    except IdempotencyInProgress:
        return _public_problem(request, "idempotency_in_progress", retry=1)
    except AuthenticationRequired:
        return _public_problem(request, "authentication_required")
    except RateLimited as error:
        return _public_problem(request, "rate_limited", retry=error.retry_after)
    except DependencyUnavailable:
        return _public_problem(request, "service_unavailable")
    except Unavailable as error:
        return _public_problem(request, "service_unavailable", retry=error.retry_after)
    response = JsonResponse(outcome.body, status=outcome.status)
    if outcome.replayed:
        response["Idempotent-Replayed"] = "true"
    return response


@sensitive_variables("data")
def _parse_public_cancel_command(data):
    required = {"identity"}
    if not required.issubset(data.keys()):
        raise ValueError("body")
    identity = data["identity"]
    if not isinstance(identity, str) or identity not in ("guest", "account"):
        raise ValueError("identity")
    expected = required | {"management_code"} if identity == "guest" else required
    if data.keys() - expected:
        raise ValueError("body")
    return PublicCancelCommand(
        identity=identity,
        management_code=data.get("management_code"),
    )


@sensitive_variables("data", "command")
def public_cancel_endpoint(request, slug, appointment_id):
    if request.method != "POST":
        return _public_problem(request, "method_not_allowed", allow="POST")
    if (
        request.headers.get("Authorization") is not None
        or request.headers.get("Modora-Workspace") is not None
        or not permitted(request)
    ):
        return _public_problem(request, "permission_denied")
    if request.GET:
        return _public_problem(request, "validation_error", fields=[("query", "invalid")])
    key = request.headers.get("Idempotency-Key")
    if key is None:
        return _public_problem(
            request, "validation_error", fields=[("idempotency_key", "required")]
        )
    data, rejected = _parse_json_body(request, _public_problem)
    if rejected is not None:
        return rejected
    try:
        command = _parse_public_cancel_command(data)
    except ValueError as error:
        return _public_problem(request, "validation_error", fields=[(str(error), "invalid")])
    try:
        outcome = public_cancellation_service().cancel(
            slug,
            source_address(request),
            request.COOKIES.get("modora_session"),
            appointment_id,
            command,
            request.modora_request_id,
            key,
        )
    except BookingNotFound:
        return _public_problem(request, "not_found")
    except InvalidAppointmentTransition:
        return _reservation_problem(request, "invalid_state_transition")
    except InvalidPublicBooking as error:
        return _public_problem(request, "validation_error", fields=[(str(error), "invalid")])
    except IdempotencyKeyInvalid:
        return _public_problem(request, "validation_error", fields=[("idempotency_key", "invalid")])
    except IdempotencyKeyReused:
        return _public_problem(request, "idempotency_key_reused")
    except IdempotencyInProgress:
        return _public_problem(request, "idempotency_in_progress", retry=1)
    except AuthenticationRequired:
        return _public_problem(request, "authentication_required")
    except RateLimited as error:
        return _public_problem(request, "rate_limited", retry=error.retry_after)
    except DependencyUnavailable:
        return _public_problem(request, "service_unavailable")
    except Unavailable as error:
        return _public_problem(request, "service_unavailable", retry=error.retry_after)
    response = JsonResponse(outcome.body, status=outcome.status)
    if outcome.replayed:
        response["Idempotent-Replayed"] = "true"
    return response
