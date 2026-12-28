from apps.legal.api.transport import (
    legal_problem,
    parse_json_body,
    parse_limit_and_cursor,
)

ALLOWED_CASE_TASK_QUERY_KEYS = frozenset({"limit", "cursor", "status", "priority"})
ALLOWED_WORKSPACE_TASK_QUERY_KEYS = frozenset(
    {"limit", "cursor", "status", "priority", "assigned_to_me", "due_before", "overdue"}
)

__all__ = [
    "parse_case_task_list_query",
    "parse_json_body",
    "parse_workspace_task_list_query",
]


def _parse_bool(request, key: str):
    raw = request.GET[key]
    if raw == "true":
        return True, None
    if raw == "false":
        return False, None
    return None, legal_problem(request, "validation_error", fields=[(key, "invalid")])


def parse_case_task_list_query(request):
    if set(request.GET) - ALLOWED_CASE_TASK_QUERY_KEYS or any(
        len(request.GET.getlist(key)) != 1 for key in request.GET
    ):
        return None, legal_problem(request, "validation_error", fields=[("query", "invalid")])
    parsed, rejected = parse_limit_and_cursor(request, default=20, maximum=50)
    if rejected is not None:
        return None, rejected
    limit, cursor = parsed
    filters = {}
    if "status" in request.GET:
        filters["status"] = request.GET["status"]
    if "priority" in request.GET:
        filters["priority"] = request.GET["priority"]
    return (limit, cursor, filters), None


def parse_workspace_task_list_query(request):
    if set(request.GET) - ALLOWED_WORKSPACE_TASK_QUERY_KEYS or any(
        len(request.GET.getlist(key)) != 1 for key in request.GET
    ):
        return None, legal_problem(request, "validation_error", fields=[("query", "invalid")])
    parsed, rejected = parse_limit_and_cursor(request, default=20, maximum=50)
    if rejected is not None:
        return None, rejected
    limit, cursor = parsed
    filters = {}
    if "status" in request.GET:
        filters["status"] = request.GET["status"]
    if "priority" in request.GET:
        filters["priority"] = request.GET["priority"]
    if "due_before" in request.GET:
        filters["due_before"] = request.GET["due_before"]
    for bool_key in ("assigned_to_me", "overdue"):
        if bool_key in request.GET:
            value, rejected = _parse_bool(request, bool_key)
            if rejected is not None:
                return None, rejected
            filters[bool_key] = value
    return (limit, cursor, filters), None
