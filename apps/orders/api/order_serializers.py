from apps.orders.api.menu_serializers import (
    LIMIT_PATTERN,
    MAX_CURSOR_LENGTH,
    parse_json_body,
    parse_optional_json_body,
)
from apps.orders.api.transport import orders_problem

ALLOWED_ORDER_QUERY_KEYS = frozenset({"limit", "cursor", "status"})

__all__ = [
    "parse_json_body",
    "parse_optional_json_body",
    "parse_order_list_query",
]


def parse_order_list_query(request):
    if set(request.GET) - ALLOWED_ORDER_QUERY_KEYS or any(
        len(request.GET.getlist(key)) != 1 for key in request.GET
    ):
        return None, orders_problem(request, "validation_error", fields=[("query", "invalid")])
    raw_limit = request.GET.get("limit", "25")
    if not LIMIT_PATTERN.fullmatch(raw_limit) or not 1 <= int(raw_limit) <= 100:
        return None, orders_problem(request, "validation_error", fields=[("limit", "invalid")])
    cursor = request.GET.get("cursor")
    if cursor is not None and len(cursor) > MAX_CURSOR_LENGTH:
        return None, orders_problem(request, "validation_error", fields=[("cursor", "invalid")])
    filters = {}
    if "status" in request.GET:
        filters["status"] = request.GET["status"]
    return (int(raw_limit), cursor, filters), None
