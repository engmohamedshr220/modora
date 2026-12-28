import json
import re
from urllib.parse import urlencode
from uuid import UUID

from django.core.exceptions import RequestDataTooBig

from apps.billing.api.errors import billing_problem
from apps.identity.api.transport import unique_object

MAX_BODY_BYTES = 16384
MAX_CURSOR_LENGTH = 1024
LIMIT_PATTERN = re.compile(r"[0-9]{1,3}", re.ASCII)
ALLOWED_LIST_FILTERS = ("status", "record_type", "customer_id")
ALLOWED_QUERY_KEYS = frozenset({"limit", "cursor", *ALLOWED_LIST_FILTERS})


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


def parse_json_body(request, *, max_bytes=MAX_BODY_BYTES):
    if request.content_type != "application/json":
        return None, billing_problem(request, "unsupported_media_type")
    try:
        length = int(request.META.get("CONTENT_LENGTH") or 0)
        if length < 0:
            return None, billing_problem(request, "validation_error", fields=[("body", "invalid")])
        if length > max_bytes:
            return None, billing_problem(request, "payload_too_large")
        body = request.read(max_bytes + 1)
        if len(body) > max_bytes:
            return None, billing_problem(request, "payload_too_large")
        data = json.loads(
            body.decode("utf-8"),
            object_pairs_hook=unique_object,
            parse_constant=_reject_nonstandard_constant,
        )
        _validate_json_unicode(data)
    except (ValueError, UnicodeError, RequestDataTooBig, RecursionError):
        return None, billing_problem(request, "validation_error", fields=[("body", "invalid")])
    return data, None


def parse_optional_json_body(request, *, max_bytes=MAX_BODY_BYTES):
    raw_length = int(request.META.get("CONTENT_LENGTH") or 0)
    if raw_length == 0:
        return {}, None
    return parse_json_body(request, max_bytes=max_bytes)


def parse_list_query(request):
    if set(request.GET) - ALLOWED_QUERY_KEYS or any(
        len(request.GET.getlist(key)) != 1 for key in request.GET
    ):
        return None, billing_problem(request, "validation_error", fields=[("query", "invalid")])
    raw_limit = request.GET.get("limit", "25")
    if not LIMIT_PATTERN.fullmatch(raw_limit) or not 1 <= int(raw_limit) <= 100:
        return None, billing_problem(request, "validation_error", fields=[("limit", "invalid")])
    cursor = request.GET.get("cursor")
    if cursor is not None and len(cursor) > MAX_CURSOR_LENGTH:
        return None, billing_problem(request, "validation_error", fields=[("cursor", "invalid")])
    filters = {}
    for key in ALLOWED_LIST_FILTERS:
        if key not in request.GET:
            continue
        raw = request.GET[key]
        if key == "customer_id":
            try:
                parsed = UUID(raw)
                if str(parsed) != raw:
                    raise ValueError
            except (ValueError, TypeError):
                return None, billing_problem(request, "validation_error", fields=[(key, "invalid")])
            filters[key] = parsed
        else:
            filters[key] = raw
    return (int(raw_limit), cursor, filters), None


def build_page_link(request, route, limit, cursor, filters):
    if cursor is None:
        return None
    params = {"limit": limit, "cursor": cursor}
    for key, value in filters.items():
        if value is not None:
            params[key] = str(value)
    return request.build_absolute_uri(route + "?" + urlencode(params))
