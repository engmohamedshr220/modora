"""HTTP transport for appointment transfer and waitlist workflows."""

from urllib.parse import urlencode

from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt

from apps.booking.api.coordination_views import _no_store, _parse_uuid
from apps.booking.api.reservation_views import (
    _HANDLED_ERRORS,
    _map_reservation_error,
    _reservation_problem,
    _resolve_actor,
)
from apps.booking.application.transfers import TransferValidation
from apps.booking.application.waitlist import (
    StaleWaitlistEntry,
    WaitlistPreconditionRequired,
    WaitlistValidation,
)
from apps.booking.bootstrap import transfer_service, waitlist_service
from apps.catalog.api.provider_views import _reject_empty_body_expected
from apps.catalog.api.serializers import _parse_json_body
from modora.api.transport import problem_response


def _error(request, error):
    if isinstance(error, (TransferValidation, WaitlistValidation)):
        return _reservation_problem(request, "validation_error", fields=error.errors)
    if isinstance(error, WaitlistPreconditionRequired):
        return problem_response(
            request,
            "precondition_required",
            428,
            "Read the current entry and retry with its ETag.",
            "اقرأ الطلب الحالي وأعد المحاولة باستخدام وسمه.",
        )
    if isinstance(error, StaleWaitlistEntry):
        return problem_response(
            request,
            "precondition_failed",
            412,
            "Reload the current entry and retry.",
            "أعد تحميل الطلب الحالي ثم حاول مجدداً.",
        )
    return _map_reservation_error(request, error)


_ERRORS = (
    *_HANDLED_ERRORS,
    TransferValidation,
    WaitlistValidation,
    WaitlistPreconditionRequired,
    StaleWaitlistEntry,
)


def _response(outcome, *, entry_key=None):
    response = JsonResponse(outcome.body, status=outcome.status)
    entry = outcome.body[entry_key] if entry_key else outcome.body
    response["ETag"] = f'"v{entry["version"]}"'
    if outcome.replayed:
        response["Idempotent-Replayed"] = "true"
    return _no_store(response)


def _actor(request, allowed):
    return _resolve_actor(
        request,
        allowed_methods=allowed,
        required_scope="appointments:write" if request.method == "POST" else "appointments:read",
    )


def _parse_query(params):
    fields = {"location_id", "service_id", "provider_id", "status", "priority"}
    if set(params) - (fields | {"limit", "cursor"}) or any(
        len(values) != 1 for _, values in params.lists()
    ):
        raise ValueError("query")
    raw = params.get("limit", "25")
    if not raw.isascii() or not raw.isdigit() or not 1 <= int(raw) <= 100:
        raise ValueError("limit")
    cursor = params.get("cursor")
    if cursor is not None and (not cursor or len(cursor) > 1024):
        raise ValueError("cursor")
    filters = {}
    for field in ("location_id", "service_id", "provider_id"):
        if field in params:
            filters[field] = _parse_uuid(params[field], field)
    for field, allowed in (
        ("status", ("waiting", "promoted", "cancelled", "expired")),
        ("priority", ("normal", "urgent")),
    ):
        if field in params:
            if params[field] not in allowed:
                raise ValueError(field)
            filters[field] = params[field]
    return int(raw), cursor, filters


def _link(request, limit, cursor, filters):
    if cursor is None:
        return None
    return request.build_absolute_uri(
        "/v1/appointment_waitlist?" + urlencode({"limit": limit, "cursor": cursor, **filters})
    )


@csrf_exempt
def transfer_endpoint(request, appointment_id):
    if request.method != "POST":
        return _no_store(_reservation_problem(request, "method_not_allowed", allow="POST"))
    actor, workspace_id, rejected = _actor(request, ("POST",))
    if rejected is not None:
        return _no_store(rejected)
    if request.GET:
        return _no_store(
            _reservation_problem(request, "validation_error", fields=[("query", "invalid")])
        )
    data, rejected = _parse_json_body(request, _reservation_problem)
    if rejected is not None:
        return _no_store(rejected)
    try:
        outcome = transfer_service().transfer(
            actor,
            workspace_id,
            appointment_id,
            data,
            request.modora_request_id,
            idempotency_key=request.headers.get("Idempotency-Key"),
        )
        return _response(outcome)
    except _ERRORS as error:
        return _no_store(_error(request, error))


@csrf_exempt
def waitlist_endpoint(request, entry_id=None, action=None):
    allowed = ("GET", "POST") if entry_id is None else (("GET",) if action is None else ("POST",))
    if request.method not in allowed:
        return _no_store(
            _reservation_problem(request, "method_not_allowed", allow=", ".join(allowed))
        )
    actor, workspace_id, rejected = _actor(request, allowed)
    if rejected is not None:
        return _no_store(rejected)
    try:
        service = waitlist_service()
        if request.method == "GET":
            rejected = _reject_empty_body_expected(request, _reservation_problem)
            if rejected is not None:
                return _no_store(rejected)
            if entry_id:
                if request.GET:
                    raise WaitlistValidation([("query", "invalid")])
                body = service.get_entry(actor, workspace_id, entry_id)
                response = JsonResponse(body)
                response["ETag"] = f'"v{body["version"]}"'
                return _no_store(response)
            try:
                limit, cursor, filters = _parse_query(request.GET)
            except ValueError as error:
                raise WaitlistValidation([(str(error), "invalid")]) from error
            results, next_cursor, previous = service.list_entries(
                actor, workspace_id, limit=limit, cursor=cursor, **filters
            )
            return _no_store(
                JsonResponse(
                    {
                        "results": results,
                        "next": _link(request, limit, next_cursor, filters),
                        "previous": _link(request, limit, previous, filters),
                    }
                )
            )
        if request.GET:
            raise WaitlistValidation([("query", "invalid")])
        if action == "cancel" and request.META.get("CONTENT_LENGTH", "") in ("", "0"):
            data = {}
        else:
            data, rejected = _parse_json_body(request, _reservation_problem)
            if rejected is not None:
                return _no_store(rejected)
        key = request.headers.get("Idempotency-Key")
        if action == "cancel":
            if data:
                raise WaitlistValidation([("body", "invalid")])
            outcome = service.cancel_entry(
                actor,
                workspace_id,
                entry_id,
                request.headers.get("If-Match"),
                request.modora_request_id,
                idempotency_key=key,
            )
        elif action == "promote":
            outcome = service.promote_entry(
                actor,
                workspace_id,
                entry_id,
                data,
                request.headers.get("If-Match"),
                request.modora_request_id,
                idempotency_key=key,
            )
        else:
            outcome = service.create_entry(
                actor, workspace_id, data, request.modora_request_id, idempotency_key=key
            )
        return _response(outcome, entry_key="entry" if action == "promote" else None)
    except _ERRORS as error:
        return _no_store(_error(request, error))
