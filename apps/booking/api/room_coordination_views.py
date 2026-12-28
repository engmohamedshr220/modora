"""HTTP transport for bounded room coordination."""

from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt

from apps.booking.api.coordination_views import (
    _coordination_problem,
    _no_store,
    _parse_date,
    _parse_uuid,
)
from apps.booking.application.authority import BookingCredential, BookingNotFound, BookingSession
from apps.booking.application.coordination import CoordinationValidation
from apps.booking.application.room_coordination import RoomCoordinationQuery
from apps.booking.bootstrap import room_coordination_service
from apps.catalog.api.provider_views import (
    _authenticate_bearer,
    _reject_empty_body_expected,
    _session_precheck,
)
from apps.catalog.application.ports import RateLimited, Unavailable
from apps.identity.api.transport import source_address
from apps.identity.application.ports import AuthenticationRequired
from apps.integrations.application.credential_types import (
    CredentialAuthenticationRequired,
    CredentialPermissionDenied,
)
from apps.workspaces.application.ports import EntitlementRequired


@csrf_exempt
def room_coordination_endpoint(request):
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
        params = request.GET
        required = {"location_id", "start_date", "end_date"}
        allowed = required | {"resource_id", "grant_id"}
        if (
            set(params) - allowed
            or required - set(params)
            or any(len(v) != 1 for _, v in params.lists())
        ):
            raise ValueError("query")
        query = RoomCoordinationQuery(
            location_id=_parse_uuid(params["location_id"], "location_id"),
            start_date=_parse_date(params["start_date"], "start_date"),
            end_date=_parse_date(params["end_date"], "end_date"),
            resource_id=_parse_uuid(params["resource_id"], "resource_id")
            if "resource_id" in params
            else None,
            grant_id=_parse_uuid(params["grant_id"], "grant_id") if "grant_id" in params else None,
        )
        return _no_store(JsonResponse(room_coordination_service().read(actor, workspace_id, query)))
    except ValueError as error:
        return _no_store(
            _coordination_problem(request, "validation_error", fields=[(str(error), "invalid")])
        )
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
