from datetime import date

from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt

from apps.booking.application.authority import (
    BookingCredential,
    BookingNotFound,
    BookingSession,
)
from apps.booking.application.daily_summary import DailySummaryService
from apps.booking.bootstrap import _booking_authority
from apps.catalog.api.provider_views import _authenticate_bearer, _session_precheck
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

_ALLOWED_QUERY = frozenset({"date"})
_REQUIRED_SCOPE = "appointments:read"


def _default_daily_summary_service():
    return DailySummaryService(authority=_booking_authority("modora:booking:daily_summary:v1"))


def _parse_date_param(query) -> date | None:
    for key in query:
        if key not in _ALLOWED_QUERY or len(query.getlist(key)) != 1:
            raise ValueError("query")
    raw = query.get("date")
    if raw is None or raw == "":
        return None
    try:
        return date.fromisoformat(raw)
    except ValueError as error:
        raise ValueError("date") from error


def _no_store_json(payload: dict, status: int = 200, request_id: str | None = None) -> JsonResponse:
    response = JsonResponse(payload, status=status)
    response["Cache-Control"] = "no-store"
    if request_id:
        response["Modora-Request-Id"] = request_id
    return response


@csrf_exempt
def daily_summary_endpoint(request):
    """GET /v1/appointments/daily_summary?date=YYYY-MM-DD."""
    request_id = getattr(request, "modora_request_id", None) or request.headers.get(
        "Modora-Request-Id"
    )
    if request.method != "GET":
        return problem_response(
            request,
            "method_not_allowed",
            405,
            "This method is not allowed.",
            "طريقة الطلب غير مسموحة.",
            allow="GET",
            headers={"Cache-Control": "no-store"},
        )

    try:
        target_date = _parse_date_param(request.GET)
    except ValueError:
        return problem_response(
            request,
            "validation_error",
            400,
            "date must be a valid YYYY-MM-DD value.",
            "يجب أن يكون التاريخ بصيغة YYYY-MM-DD صالحة.",
            headers={"Cache-Control": "no-store"},
        )

    if request.headers.get("Authorization") is not None:
        credential, rejected = _authenticate_bearer(
            request,
            required_scope=_REQUIRED_SCOPE,
            problem_fn=profile_problem,
        )
        if rejected is not None:
            rejected["Cache-Control"] = "no-store"
            return rejected
        actor = BookingCredential(credential_id=credential.credential_id)
        workspace_id = credential.workspace_id
    else:
        workspace_id, rejected = _session_precheck(
            request,
            allowed_methods=("GET",),
            problem_fn=profile_problem,
        )
        if rejected is not None:
            rejected["Cache-Control"] = "no-store"
            return rejected
        actor = BookingSession(
            token=request.COOKIES.get("modora_session"),
            source=source_address(request),
        )

    try:
        payload = _default_daily_summary_service().get_summary(
            actor=actor,
            workspace_id=workspace_id,
            target_date=target_date,
        )
    except AuthenticationRequired:
        response = profile_problem(request, "authentication_required")
        response["Cache-Control"] = "no-store"
        return response
    except CredentialAuthenticationRequired:
        response = profile_problem(request, "authentication_required")
        response["WWW-Authenticate"] = "Bearer"
        response["Cache-Control"] = "no-store"
        return response
    except CredentialPermissionDenied:
        response = profile_problem(request, "permission_denied")
        response["Cache-Control"] = "no-store"
        return response
    except EntitlementRequired:
        response = profile_problem(request, "entitlement_required")
        response["Cache-Control"] = "no-store"
        return response
    except BookingNotFound:
        response = profile_problem(request, "not_found")
        response["Cache-Control"] = "no-store"
        return response
    except RateLimited as error:
        response = profile_problem(request, "rate_limited", retry=error.retry_after)
        response["Cache-Control"] = "no-store"
        return response
    except Unavailable as error:
        response = profile_problem(request, "service_unavailable", retry=error.retry_after)
        response["Cache-Control"] = "no-store"
        return response

    return _no_store_json(payload, status=200, request_id=request_id)
