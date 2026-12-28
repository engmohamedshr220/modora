"""Thin HTTP endpoint for coordinated multi-location provider schedules."""

from __future__ import annotations

from datetime import date
from uuid import UUID

from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt

from apps.booking.application.authority import BookingCredential, BookingNotFound, BookingSession
from apps.booking.application.coordination import CoordinationValidation, ScheduleCoordinationQuery
from apps.booking.bootstrap import schedule_coordination_service
from apps.catalog.api.provider_views import (
    _authenticate_bearer,
    _reject_empty_body_expected,
    _session_precheck,
)
from apps.catalog.api.transport import profile_problem
from apps.catalog.application.ports import RateLimited, Unavailable
from apps.identity.api.transport import source_address
from apps.identity.application.ports import AuthenticationRequired
from apps.integrations.application.credential_types import (
    CredentialAuthenticationRequired,
    CredentialPermissionDenied,
)
from apps.workspaces.application.ports import EntitlementRequired
from modora.api.transport import problem_response

_REQUIRED_KEYS = frozenset({"provider_id", "start_date", "end_date"})
_ALLOWED_KEYS = _REQUIRED_KEYS | frozenset({"location_id"})


def _coordination_problem(request, code, **kwargs):
    if code == "not_found":
        return problem_response(
            request,
            code,
            404,
            "Coordinated schedule not found.",
            "الجدول المنسق غير موجود.",
        )
    return profile_problem(request, code, **kwargs)


def _no_store(response):
    response["Cache-Control"] = "no-store"
    return response


def _parse_uuid(raw: str, field: str) -> UUID:
    try:
        parsed = UUID(raw)
    except ValueError as error:
        raise ValueError(field) from error
    if str(parsed) != raw:
        raise ValueError(field)
    return parsed


def _parse_date(raw: str, field: str) -> date:
    try:
        parsed = date.fromisoformat(raw)
    except ValueError as error:
        raise ValueError(field) from error
    if parsed.isoformat() != raw or not 2 <= parsed.year <= 9998:
        raise ValueError(field)
    return parsed


def _parse_query(params) -> ScheduleCoordinationQuery:
    keys = set(params)
    if keys - _ALLOWED_KEYS or any(len(values) != 1 for _, values in params.lists()):
        raise ValueError("query")
    if _REQUIRED_KEYS - keys:
        missing = sorted(_REQUIRED_KEYS - keys)[0]
        raise ValueError(missing)
    provider_id = _parse_uuid(params["provider_id"], "provider_id")
    start_date = _parse_date(params["start_date"], "start_date")
    end_date = _parse_date(params["end_date"], "end_date")
    location_id = (
        _parse_uuid(params["location_id"], "location_id") if "location_id" in params else None
    )
    return ScheduleCoordinationQuery(
        provider_id=provider_id,
        start_date=start_date,
        end_date=end_date,
        location_id=location_id,
    )


@csrf_exempt
def schedule_coordination_endpoint(request):
    if request.method != "GET":
        return _no_store(_coordination_problem(request, "method_not_allowed", allow="GET"))
    if request.headers.get("Authorization") is not None:
        credential, rejected = _authenticate_bearer(
            request, required_scope="appointments:read", problem_fn=_coordination_problem
        )
        if rejected is not None:
            return _no_store(rejected)
        actor = BookingCredential(credential.credential_id)
        workspace_id = credential.workspace_id
    else:
        workspace_id, rejected = _session_precheck(
            request, allowed_methods=("GET",), problem_fn=_coordination_problem
        )
        if rejected is not None:
            return _no_store(rejected)
        actor = BookingSession(request.COOKIES.get("modora_session"), source_address(request))

    rejected = _reject_empty_body_expected(request, _coordination_problem)
    if rejected is not None:
        return _no_store(rejected)

    try:
        query = _parse_query(request.GET)
    except ValueError as error:
        return _no_store(
            _coordination_problem(request, "validation_error", fields=[(str(error), "invalid")])
        )

    try:
        payload = schedule_coordination_service().read(actor, workspace_id, query)
        return _no_store(JsonResponse(payload))
    except CoordinationValidation as error:
        return _no_store(
            _coordination_problem(request, "validation_error", fields=[(error.field, "invalid")])
        )
    except (AuthenticationRequired, CredentialAuthenticationRequired):
        response = _coordination_problem(request, "authentication_required")
        if request.headers.get("Authorization") is not None:
            response["WWW-Authenticate"] = "Bearer"
        return _no_store(response)
    except CredentialPermissionDenied:
        return _no_store(_coordination_problem(request, "permission_denied"))
    except EntitlementRequired:
        return _no_store(_coordination_problem(request, "entitlement_required"))
    except BookingNotFound:
        return _no_store(_coordination_problem(request, "not_found"))
    except RateLimited as error:
        return _no_store(_coordination_problem(request, "rate_limited", retry=error.retry_after))
    except Unavailable as error:
        return _no_store(
            _coordination_problem(request, "service_unavailable", retry=error.retry_after)
        )
    except Exception:  # noqa: BLE001
        return _no_store(_coordination_problem(request, "internal_error"))
