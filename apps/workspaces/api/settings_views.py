from django.http import JsonResponse

from apps.identity.api.transport import source_address
from apps.identity.application.ports import AuthenticationRequired
from apps.workspaces.api.serializers import parse_settings
from apps.workspaces.api.transport import settings_guard, settings_scope, workspace_problem
from apps.workspaces.application.ports import (
    RateLimited,
    SettingsNotFound,
    SettingsValidation,
    StaleSettings,
    Unavailable,
)
from apps.workspaces.bootstrap import settings_service


def current_workspace_endpoint(request):
    rejected = settings_guard(request)
    if rejected is not None:
        return rejected
    workspace_id, rejected = settings_scope(request)
    if rejected is not None:
        return rejected
    values = None
    if request.method == "PATCH":
        values, rejected = parse_settings(request)
        if rejected is not None:
            return rejected
    try:
        service = settings_service()
        token = request.COOKIES.get("modora_session")
        if values is None:
            snapshot = service.read(token, workspace_id)
        else:
            data, tag = values
            snapshot = service.update_workspace_settings(
                token, workspace_id, data, tag, source_address(request), request.modora_request_id
            )
        response = JsonResponse(snapshot.body)
        response["ETag"] = snapshot.etag
        return response
    except AuthenticationRequired:
        return workspace_problem(request, "authentication_required")
    except SettingsNotFound:
        return workspace_problem(request, "not_found")
    except SettingsValidation as error:
        return workspace_problem(request, "validation_error", fields=error.errors)
    except StaleSettings:
        return workspace_problem(request, "precondition_failed")
    except RateLimited as error:
        return workspace_problem(request, "rate_limited", retry=error.retry_after)
    except Unavailable as error:
        return workspace_problem(request, "service_unavailable", retry=error.retry_after)
    except Exception:  # noqa: BLE001
        return workspace_problem(request, "internal_error")
