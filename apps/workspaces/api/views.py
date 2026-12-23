from django.http import JsonResponse

from apps.identity.api.transport import source_address
from apps.identity.application.ports import AuthenticationRequired, DependencyUnavailable
from apps.identity.application.sessions import current_account_id
from apps.workspaces.api.serializers import parse_create
from apps.workspaces.api.transport import guard, workspace_problem
from apps.workspaces.application.ports import (
    AlreadyOwned,
    InProgress,
    KeyReused,
    RateLimited,
    SettingsNotFound,
    Unavailable,
    WorkspaceValidation,
)
from apps.workspaces.application.provisioning import read_owned_workspace
from apps.workspaces.bootstrap import provisioning_service


def workspace_endpoint(request, operation):
    method = "GET" if operation == "owned" else "POST"
    rejected = guard(request, method)
    if rejected is not None:
        return rejected
    values = None
    if method == "POST":
        values, rejected = parse_create(request)
        if rejected is not None:
            return rejected
    try:
        token = request.COOKIES.get("modora_session")
        if operation == "owned":
            return JsonResponse({"workspace": read_owned_workspace(token, current_account_id)})
        name, locale, key = values
        result = provisioning_service().create(
            token, name, locale, key, source_address(request), request.modora_request_id
        )
        response = JsonResponse(result.body, status=201)
        if result.replayed:
            response["Idempotent-Replayed"] = "true"
        return response
    except WorkspaceValidation as error:
        return workspace_problem(request, "validation_error", fields=[(error.field, error.code)])
    except SettingsNotFound:
        return workspace_problem(request, "not_found")
    except AuthenticationRequired:
        return workspace_problem(request, "authentication_required")
    except InProgress:
        return workspace_problem(request, "idempotency_in_progress", retry=1)
    except KeyReused:
        return workspace_problem(request, "idempotency_key_reused")
    except AlreadyOwned:
        return workspace_problem(request, "workspace_already_owned")
    except RateLimited as error:
        return workspace_problem(request, "rate_limited", retry=error.retry_after)
    except Unavailable as error:
        return workspace_problem(request, "service_unavailable", retry=error.retry_after)
    except DependencyUnavailable:
        return workspace_problem(request, "service_unavailable")
    except Exception:  # noqa: BLE001
        return workspace_problem(request, "internal_error")
