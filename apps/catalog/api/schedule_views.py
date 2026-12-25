from datetime import date
from functools import partial
from uuid import UUID

from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt

from apps.catalog.api.provider_views import (
    _authenticate_bearer,
    _reject_empty_body_expected,
    _session_precheck,
)
from apps.catalog.api.serializers import _parse_json_body
from apps.catalog.api.transport import profile_problem
from apps.catalog.application.ports import RateLimited, Unavailable
from apps.catalog.application.schedule_exceptions import read_date_rule, replace_date_rule
from apps.catalog.application.schedules import (
    CredentialActor,
    ScheduleNotFound,
    SchedulePreconditionRequired,
    ScheduleValidation,
    SessionActor,
    StaleSchedule,
)
from apps.catalog.bootstrap import schedule_service
from apps.identity.api.transport import source_address
from apps.identity.application.ports import AuthenticationRequired
from apps.integrations.application.credential_types import (
    CredentialAuthenticationRequired,
    CredentialPermissionDenied,
)
from apps.workspaces.application.ports import EntitlementRequired
from modora.api.transport import problem_response


def schedule_problem(request, code, **kwargs):
    messages = {
        "not_found": (404, "Schedule not found.", "الجدول غير موجود."),
        "precondition_failed": (412, "Reload the latest schedule.", "أعد تحميل أحدث جدول."),
        "precondition_required": (
            428,
            "Send the current schedule ETag.",
            "أرسل وسم إصدار الجدول الحالي.",
        ),
    }
    if code in messages:
        return problem_response(request, code, *messages[code], **kwargs)
    return profile_problem(request, code, **kwargs)


def _date_target(request, local_date):
    try:
        parsed = date.fromisoformat(local_date)
        if parsed.isoformat() != local_date:
            raise ValueError
    except ValueError as error:
        raise ScheduleValidation("local_date") from error
    if not request.GET:
        return parsed, None
    if set(request.GET) != {"provider_id"} or len(request.GET.getlist("provider_id")) != 1:
        raise ScheduleValidation("query")
    raw = request.GET["provider_id"]
    try:
        provider_id = UUID(raw)
        if str(provider_id) != raw:
            raise ValueError
    except ValueError as error:
        raise ScheduleValidation("provider_id") from error
    return parsed, provider_id


@csrf_exempt
def schedule_endpoint(request, location_id, provider_id=None, *, local_date=None, breaks=False):
    if request.method not in ("GET", "PATCH"):
        return schedule_problem(request, "method_not_allowed", allow="GET, PATCH")

    if request.headers.get("Authorization") is not None:
        credential, rejected = _authenticate_bearer(
            request,
            required_scope="catalog:read" if request.method == "GET" else "catalog:write",
            problem_fn=schedule_problem,
        )
        if rejected is not None:
            return rejected
        actor = CredentialActor(credential.credential_id)
        workspace_id = credential.workspace_id
    else:
        workspace_id, rejected = _session_precheck(
            request, allowed_methods=("GET", "PATCH"), problem_fn=schedule_problem
        )
        if rejected is not None:
            return rejected
        actor = SessionActor(request.COOKIES.get("modora_session"), source_address(request))
    try:
        service = schedule_service()
        if local_date is not None:
            parsed, provider_id = _date_target(request, local_date)
            target = (service, actor, workspace_id, location_id, parsed, provider_id)
            read, replace = partial(read_date_rule, *target), partial(replace_date_rule, *target)
        else:
            if request.GET:
                raise ScheduleValidation("query")
            target = (actor, workspace_id, provider_id, location_id)
            read, replace = (
                partial(service.read, *target, breaks=breaks),
                partial(service.replace, *target, breaks=breaks),
            )
        if request.method == "GET":
            rejected = _reject_empty_body_expected(request, schedule_problem)
            if rejected is not None:
                return rejected
            snapshot = read()
        else:
            payload, rejected = _parse_json_body(request, schedule_problem)
            if rejected is not None:
                return rejected
            snapshot = replace(
                payload,
                request.headers.get("If-Match"),
                request.modora_request_id,
            )
    except ScheduleNotFound:
        return schedule_problem(request, "not_found")
    except ScheduleValidation as error:
        return schedule_problem(request, "validation_error", fields=[(str(error), "invalid")])
    except SchedulePreconditionRequired:
        return schedule_problem(request, "precondition_required")
    except StaleSchedule:
        return schedule_problem(request, "precondition_failed")
    except AuthenticationRequired:
        return schedule_problem(request, "authentication_required")
    except CredentialAuthenticationRequired:
        response = schedule_problem(request, "authentication_required")
        response["WWW-Authenticate"] = "Bearer"
        return response
    except CredentialPermissionDenied:
        return schedule_problem(request, "permission_denied")
    except EntitlementRequired:
        return schedule_problem(request, "entitlement_required")
    except RateLimited as error:
        return schedule_problem(request, "rate_limited", retry=error.retry_after)
    except Unavailable as error:
        return schedule_problem(request, "service_unavailable", retry=error.retry_after)
    response = JsonResponse(snapshot)
    response["ETag"] = f'"v{snapshot["version"]}"'
    return response
