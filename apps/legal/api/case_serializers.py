from uuid import UUID

from apps.legal.api.transport import (
    legal_problem,
    parse_json_body,
    parse_limit_and_cursor,
)

ALLOWED_CASE_QUERY_KEYS = frozenset({"limit", "cursor", "status", "case_type", "lead_account_id"})

__all__ = ["parse_case_list_query", "parse_json_body"]


def parse_case_list_query(request):
    if set(request.GET) - ALLOWED_CASE_QUERY_KEYS or any(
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
    if "case_type" in request.GET:
        filters["case_type"] = request.GET["case_type"].strip().lower()
    if "lead_account_id" in request.GET:
        raw_lead = request.GET["lead_account_id"]
        try:
            lead_uuid = UUID(raw_lead)
            if str(lead_uuid) != raw_lead:
                raise ValueError
        except ValueError:
            return None, legal_problem(
                request, "validation_error", fields=[("lead_account_id", "invalid")]
            )
        filters["lead_account_id"] = lead_uuid
    return (limit, cursor, filters), None
