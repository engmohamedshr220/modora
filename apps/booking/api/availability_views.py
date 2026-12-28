from datetime import date
from urllib.parse import urlencode
from uuid import UUID

from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt

from apps.booking.application.authority import BookingCredential, BookingNotFound, BookingSession
from apps.booking.application.availability import (
    AvailabilityQuery,
    InvalidOfferingCursor,
    parse_resource_ids_query,
)
from apps.booking.bootstrap import availability_service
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
from modora.api.pagination import MAX_CURSOR_LENGTH, page_envelope
from modora.api.transport import problem_response

_AVAILABILITY_KEYS = {"service_id", "provider_id", "location_id", "date"}
_AVAILABILITY_OPTIONAL_KEYS = {"resource_ids"}


def _availability_problem(request, code, **kwargs):
    if code == "not_found":
        return problem_response(
            request, code, 404, "Appointment offering not found.", "خدمة الموعد غير موجودة."
        )
    return profile_problem(request, code, **kwargs)


def _parse_availability(params):
    param_keys = set(params)
    if (
        not _AVAILABILITY_KEYS.issubset(param_keys)
        or param_keys - (_AVAILABILITY_KEYS | _AVAILABILITY_OPTIONAL_KEYS)
        or any(len(values) != 1 for _, values in params.lists())
    ):
        raise ValueError("query")
    identifiers = []
    for field in ("service_id", "provider_id", "location_id"):
        raw = params[field]
        try:
            parsed = UUID(raw)
        except ValueError as error:
            raise ValueError(field) from error
        if str(parsed) != raw:
            raise ValueError(field)
        identifiers.append(parsed)
    try:
        local_date = date.fromisoformat(params["date"])
    except ValueError as error:
        raise ValueError("date") from error
    if local_date.isoformat() != params["date"] or not 2 <= local_date.year <= 9998:
        raise ValueError("date")
    resource_ids = parse_resource_ids_query(params.get("resource_ids"))
    return AvailabilityQuery(*identifiers, local_date, resource_ids=resource_ids)


def _parse_offering_cursor(params):
    if set(params) - {"cursor"} or len(params.getlist("cursor")) > 1:
        raise ValueError("query")
    cursor = params.get("cursor")
    if cursor is not None and not 0 < len(cursor) <= MAX_CURSOR_LENGTH:
        raise ValueError("cursor")
    return cursor


def _offerings_response(request, service, actor, workspace_id, cursor):
    rows, following, previous = service.offerings(actor, workspace_id, cursor)

    def link(position):
        if position is None:
            return None
        return request.build_absolute_uri(request.path + "?" + urlencode({"cursor": position}))

    return JsonResponse(page_envelope(rows, link(following), link(previous)))


@csrf_exempt
def availability_endpoint(request, *, list_offerings=False):
    if request.method != "GET":
        return _availability_problem(request, "method_not_allowed", allow="GET")
    if request.headers.get("Authorization") is not None:
        credential, rejected = _authenticate_bearer(
            request, required_scope="appointments:read", problem_fn=_availability_problem
        )
        if rejected is not None:
            return rejected
        actor = BookingCredential(credential.credential_id)
        workspace_id = credential.workspace_id
    else:
        workspace_id, rejected = _session_precheck(
            request, allowed_methods=("GET",), problem_fn=_availability_problem
        )
        if rejected is not None:
            return rejected
        actor = BookingSession(request.COOKIES.get("modora_session"), source_address(request))

    rejected = _reject_empty_body_expected(request, _availability_problem)
    if rejected is not None:
        return rejected
    try:
        query = (
            _parse_offering_cursor(request.GET)
            if list_offerings
            else _parse_availability(request.GET)
        )
    except ValueError as error:
        return _availability_problem(request, "validation_error", fields=[(str(error), "invalid")])
    service = availability_service()
    try:
        if list_offerings:
            return _offerings_response(request, service, actor, workspace_id, query)
        return JsonResponse(service.availability(actor, workspace_id, query))
    except InvalidOfferingCursor:
        return _availability_problem(request, "validation_error", fields=[("cursor", "invalid")])
    except BookingNotFound:
        return _availability_problem(request, "not_found")
    except AuthenticationRequired:
        return _availability_problem(request, "authentication_required")
    except CredentialAuthenticationRequired:
        response = _availability_problem(request, "authentication_required")
        response["WWW-Authenticate"] = "Bearer"
        return response
    except CredentialPermissionDenied:
        return _availability_problem(request, "permission_denied")
    except EntitlementRequired:
        return _availability_problem(request, "entitlement_required")
    except RateLimited as error:
        return _availability_problem(request, "rate_limited", retry=error.retry_after)
    except Unavailable as error:
        return _availability_problem(request, "service_unavailable", retry=error.retry_after)
