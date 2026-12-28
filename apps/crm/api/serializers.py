import json
import re
from urllib.parse import urlencode
from uuid import UUID

from django.core.exceptions import RequestDataTooBig

from apps.crm.api.transport import crm_problem
from apps.identity.api.transport import unique_object

MAX_BODY_BYTES = 8192
MAX_CURSOR_LENGTH = 1024
LIMIT_PATTERN = re.compile(r"[0-9]{1,3}", re.ASCII)
LEAD_FILTER_KEYS = ("source", "assignee_membership_id")
ALLOWED_LEAD_QUERY_KEYS = frozenset({"limit", "cursor", *LEAD_FILTER_KEYS})
ASSIGNEE_FILTER_KEYS = ("branch_id", "department_id", "visible")
ALLOWED_ASSIGNEE_QUERY_KEYS = frozenset({"limit", "cursor", "visible", *ASSIGNEE_FILTER_KEYS})
FOLLOW_UP_FILTER_KEYS = {"status", "assigned_to", "assignee_membership_id", "deal_id"}


def parse_json_body(request, *, max_bytes=MAX_BODY_BYTES):
    if request.content_type != "application/json":
        return None, crm_problem(request, "unsupported_media_type")
    try:
        length = int(request.META.get("CONTENT_LENGTH") or 0)
        if length < 0:
            return None, crm_problem(request, "validation_error", fields=[("body", "invalid")])
        if length > max_bytes:
            return None, crm_problem(request, "payload_too_large")
        body = request.read(max_bytes + 1)
        if len(body) > max_bytes:
            return None, crm_problem(request, "payload_too_large")
        data = json.loads(
            body.decode("utf-8"),
            object_pairs_hook=unique_object,
            parse_constant=_reject_nonstandard_constant,
        )
        _validate_json_unicode(data)
    except (ValueError, UnicodeError, RequestDataTooBig, RecursionError):
        return None, crm_problem(request, "validation_error", fields=[("body", "invalid")])
    return data, None


def parse_deal_list_query(request, *, activity=False):
    allowed = {"limit", "cursor"} if activity else {"limit", "cursor", "stage"}
    if set(request.GET) - allowed or any(len(request.GET.getlist(key)) != 1 for key in request.GET):
        return None, crm_problem(request, "validation_error", fields=[("query", "invalid")])
    raw_limit = request.GET.get("limit", "25")
    if not LIMIT_PATTERN.fullmatch(raw_limit) or not 1 <= int(raw_limit) <= 100:
        return None, crm_problem(request, "validation_error", fields=[("limit", "invalid")])
    cursor = request.GET.get("cursor")
    if cursor is not None and len(cursor) > MAX_CURSOR_LENGTH:
        return None, crm_problem(request, "validation_error", fields=[("cursor", "invalid")])
    filters = {"stage": request.GET["stage"]} if "stage" in request.GET else {}
    return (int(raw_limit), cursor, filters), None


def parse_follow_up_query(request, *, assignees=False, deal_history=False):
    filter_keys = set() if assignees else {"status"} if deal_history else FOLLOW_UP_FILTER_KEYS
    if set(request.GET) - {"limit", "cursor", *filter_keys} or any(
        len(request.GET.getlist(key)) != 1 for key in request.GET
    ):
        return None, crm_problem(request, "validation_error", fields=[("query", "invalid")])
    raw_limit = request.GET.get("limit", "25")
    if not LIMIT_PATTERN.fullmatch(raw_limit) or not 1 <= int(raw_limit) <= 100:
        return None, crm_problem(request, "validation_error", fields=[("limit", "invalid")])
    cursor = request.GET.get("cursor")
    if cursor is not None and len(cursor) > MAX_CURSOR_LENGTH:
        return None, crm_problem(request, "validation_error", fields=[("cursor", "invalid")])
    filters = {key: request.GET[key] for key in filter_keys if key in request.GET}
    for key in ("assignee_membership_id", "deal_id"):
        if key not in filters:
            continue
        raw = filters[key]
        try:
            value = UUID(raw)
            if str(value) != raw:
                raise ValueError
        except ValueError:
            return None, crm_problem(request, "validation_error", fields=[(key, "invalid")])
        filters[key] = value
    return (int(raw_limit), cursor, filters), None


def _reject_nonstandard_constant(value):
    raise ValueError(f"Invalid JSON constant: {value}")


def _validate_json_unicode(value):
    pending = [value]
    while pending:
        current = pending.pop()
        if isinstance(current, str):
            if any(0xD800 <= ord(char) <= 0xDFFF for char in current):
                raise ValueError("JSON strings cannot contain unpaired surrogates.")
        elif isinstance(current, list):
            pending.extend(current)
        elif isinstance(current, dict):
            pending.extend(current.keys())
            pending.extend(current.values())


def parse_list_query(request, *, assignees=False):
    allowed = ALLOWED_ASSIGNEE_QUERY_KEYS if assignees else ALLOWED_LEAD_QUERY_KEYS
    if set(request.GET) - allowed or any(len(request.GET.getlist(key)) != 1 for key in request.GET):
        return None, crm_problem(request, "validation_error", fields=[("query", "invalid")])
    raw_limit = request.GET.get("limit", "25")
    if not LIMIT_PATTERN.fullmatch(raw_limit) or not 1 <= int(raw_limit) <= 100:
        return None, crm_problem(request, "validation_error", fields=[("limit", "invalid")])
    cursor = request.GET.get("cursor")
    if cursor is not None and len(cursor) > MAX_CURSOR_LENGTH:
        return None, crm_problem(request, "validation_error", fields=[("cursor", "invalid")])
    keys = ASSIGNEE_FILTER_KEYS if assignees else LEAD_FILTER_KEYS
    filters = {key: request.GET[key] for key in keys if key in request.GET}
    if assignees:
        if "visible" in request.GET and request.GET["visible"] != "1":
            return None, crm_problem(request, "validation_error", fields=[("visible", "invalid")])
        if "visible" in request.GET and set(request.GET) & {"branch_id", "department_id"}:
            return None, crm_problem(request, "validation_error", fields=[("query", "invalid")])
        for key, raw in tuple(filters.items()):
            if key == "visible":
                continue
            try:
                value = UUID(raw)
                if str(value) != raw:
                    raise ValueError
            except (ValueError, TypeError):
                return None, crm_problem(request, "validation_error", fields=[(key, "invalid")])
            filters[key] = value
        if "visible" in request.GET:
            filters["visible"] = "1"
    return (int(raw_limit), cursor, filters), None


def build_page_link(request, route, limit, cursor, filters):
    if cursor is None:
        return None
    params = {"limit": limit, "cursor": cursor}
    for key, value in filters.items():
        if value is not None:
            params[key] = str(value)
    return request.build_absolute_uri(route + "?" + urlencode(params))
