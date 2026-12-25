import json
import re
from urllib.parse import urlencode

from django.core.exceptions import RequestDataTooBig

from apps.customers.api.transport import customer_problem
from apps.identity.api.transport import unique_object

MAX_PAYLOAD_BYTES = 8192
MAX_CURSOR_LENGTH = 1024
_LIMIT_PATTERN = re.compile(r"[0-9]{1,3}", re.ASCII)
_CUSTOMER_QUERY_KEYS = frozenset({"limit", "cursor", "q", "email", "phone", "is_active"})


def parse_customer_json_body(request):
    if request.content_type != "application/json":
        return None, customer_problem(request, "unsupported_media_type")
    try:
        length = int(request.META.get("CONTENT_LENGTH") or 0)
        if length < 0:
            raise ValueError
        if length > MAX_PAYLOAD_BYTES:
            return None, customer_problem(request, "payload_too_large")
        body = request.read(MAX_PAYLOAD_BYTES + 1)
        if len(body) > MAX_PAYLOAD_BYTES:
            return None, customer_problem(request, "payload_too_large")
        data = json.loads(body.decode("utf-8"), object_pairs_hook=unique_object)
    except (ValueError, UnicodeError, RequestDataTooBig, RecursionError):
        return None, customer_problem(request, "validation_error", fields=[("body", "invalid")])
    if not isinstance(data, dict):
        return None, customer_problem(request, "validation_error", fields=[("body", "invalid")])
    return (
        data,
        request.headers.get("If-Match"),
        request.headers.get("Idempotency-Key"),
    ), None


def parse_customer_list_query(request):
    if set(request.GET) - _CUSTOMER_QUERY_KEYS or any(
        len(request.GET.getlist(key)) != 1 for key in request.GET
    ):
        return None, customer_problem(request, "validation_error", fields=[("query", "invalid")])

    raw_limit = request.GET.get("limit", "25")
    if not _LIMIT_PATTERN.fullmatch(raw_limit) or not 1 <= int(raw_limit) <= 100:
        return None, customer_problem(request, "validation_error", fields=[("limit", "invalid")])
    limit = int(raw_limit)

    cursor = request.GET.get("cursor")
    if cursor is not None and (not isinstance(cursor, str) or len(cursor) > MAX_CURSOR_LENGTH):
        return None, customer_problem(request, "validation_error", fields=[("cursor", "invalid")])

    filters = {}
    if "q" in request.GET:
        q = request.GET["q"].strip()
        if len(q) > 160:
            return None, customer_problem(request, "validation_error", fields=[("q", "invalid")])
        if q:
            filters["q"] = q

    if "email" in request.GET:
        email = request.GET["email"].strip().lower()
        if not email or len(email) > 254:
            return None, customer_problem(
                request, "validation_error", fields=[("email", "invalid")]
            )
        filters["email"] = email

    if "phone" in request.GET:
        phone = re.sub(r"[\s().-]+", "", request.GET["phone"].strip())
        if not phone or len(phone) > 32:
            return None, customer_problem(
                request, "validation_error", fields=[("phone", "invalid")]
            )
        filters["phone"] = phone

    if "is_active" in request.GET:
        raw_bool = request.GET["is_active"]
        if raw_bool == "true":
            filters["is_active"] = True
        elif raw_bool == "false":
            filters["is_active"] = False
        else:
            return None, customer_problem(
                request, "validation_error", fields=[("is_active", "invalid")]
            )

    return (limit, cursor, filters), None


def build_customer_page_link(request, limit, cursor, filters):
    if cursor is None:
        return None
    params = {"limit": limit, "cursor": cursor}
    for key in ("q", "email", "phone"):
        if key in filters:
            params[key] = filters[key]
    if "is_active" in filters:
        params["is_active"] = "true" if filters["is_active"] else "false"
    return request.build_absolute_uri("/v1/customers?" + urlencode(params))
