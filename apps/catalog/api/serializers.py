import json
import re
from urllib.parse import urlencode
from uuid import UUID

from django.core.exceptions import RequestDataTooBig

from apps.catalog.api.transport import (
    assignment_problem,
    location_problem,
    profile_problem,
    provider_problem,
    service_problem,
)
from apps.identity.api.transport import unique_object

MAX_PROFILE_PAYLOAD_BYTES = 8192
MAX_CURSOR_LENGTH = 1024
_LIMIT_PATTERN = re.compile(r"[0-9]{1,3}", re.ASCII)
_LOCATION_QUERY_KEYS = frozenset({"limit", "cursor", "kind", "is_active", "is_public"})
_SERVICE_QUERY_KEYS = frozenset({"limit", "cursor", "booking_model", "is_active", "is_public"})
_PROVIDER_QUERY_KEYS = frozenset({"limit", "cursor", "is_active"})
_ASSIGNMENT_QUERY_KEYS = frozenset({"limit", "cursor", "provider_id", "service_id", "location_id"})


def _parse_json_body(request, problem_fn):
    if request.content_type != "application/json":
        return None, problem_fn(request, "unsupported_media_type")
    try:
        length = int(request.META.get("CONTENT_LENGTH") or 0)
        if length < 0:
            raise ValueError
        if length > MAX_PROFILE_PAYLOAD_BYTES:
            return None, problem_fn(request, "payload_too_large")
        body = request.read(MAX_PROFILE_PAYLOAD_BYTES + 1)
        if len(body) > MAX_PROFILE_PAYLOAD_BYTES:
            return None, problem_fn(request, "payload_too_large")
        data = json.loads(body.decode("utf-8"), object_pairs_hook=unique_object)
    except (ValueError, UnicodeError, RequestDataTooBig, RecursionError):
        return None, problem_fn(request, "validation_error", fields=[("body", "invalid")])
    if not isinstance(data, dict):
        return None, problem_fn(request, "validation_error", fields=[("body", "invalid")])
    return data, None


def parse_profile_patch(request):
    data, rejected = _parse_json_body(request, profile_problem)
    if rejected is not None:
        return None, rejected
    return (
        data,
        request.headers.get("If-Match"),
        request.headers.get("Idempotency-Key"),
    ), None


def parse_location_body(request):
    data, rejected = _parse_json_body(request, location_problem)
    if rejected is not None:
        return None, rejected
    return (
        data,
        request.headers.get("If-Match"),
        request.headers.get("Idempotency-Key"),
    ), None


def parse_location_list_query(request):
    if set(request.GET) - _LOCATION_QUERY_KEYS or any(
        len(request.GET.getlist(key)) != 1 for key in request.GET
    ):
        return None, location_problem(request, "validation_error", fields=[("query", "invalid")])

    raw_limit = request.GET.get("limit", "25")
    if not _LIMIT_PATTERN.fullmatch(raw_limit) or not 1 <= int(raw_limit) <= 100:
        return None, location_problem(request, "validation_error", fields=[("limit", "invalid")])
    limit = int(raw_limit)

    cursor = request.GET.get("cursor")
    if cursor is not None and (not isinstance(cursor, str) or len(cursor) > MAX_CURSOR_LENGTH):
        return None, location_problem(request, "validation_error", fields=[("cursor", "invalid")])

    filters = {}
    if "kind" in request.GET:
        kind = request.GET["kind"]
        if kind not in ("physical", "virtual"):
            return None, location_problem(request, "validation_error", fields=[("kind", "invalid")])
        filters["kind"] = kind

    for bool_key in ("is_active", "is_public"):
        if bool_key in request.GET:
            raw_bool = request.GET[bool_key]
            if raw_bool == "true":
                filters[bool_key] = True
            elif raw_bool == "false":
                filters[bool_key] = False
            else:
                return None, location_problem(
                    request, "validation_error", fields=[(bool_key, "invalid")]
                )

    return (limit, cursor, filters), None


def build_location_page_link(request, limit, cursor, filters):
    if cursor is None:
        return None
    params = {"limit": limit, "cursor": cursor}
    if "kind" in filters:
        params["kind"] = filters["kind"]
    for bool_key in ("is_active", "is_public"):
        if bool_key in filters:
            params[bool_key] = "true" if filters[bool_key] else "false"
    return request.build_absolute_uri("/v1/locations?" + urlencode(params))


def parse_service_body(request):
    data, rejected = _parse_json_body(request, service_problem)
    if rejected is not None:
        return None, rejected
    return (
        data,
        request.headers.get("If-Match"),
        request.headers.get("Idempotency-Key"),
    ), None


def parse_service_list_query(request):
    if set(request.GET) - _SERVICE_QUERY_KEYS or any(
        len(request.GET.getlist(key)) != 1 for key in request.GET
    ):
        return None, service_problem(request, "validation_error", fields=[("query", "invalid")])

    raw_limit = request.GET.get("limit", "25")
    if not _LIMIT_PATTERN.fullmatch(raw_limit) or not 1 <= int(raw_limit) <= 100:
        return None, service_problem(request, "validation_error", fields=[("limit", "invalid")])
    limit = int(raw_limit)

    cursor = request.GET.get("cursor")
    if cursor is not None and (not isinstance(cursor, str) or len(cursor) > MAX_CURSOR_LENGTH):
        return None, service_problem(request, "validation_error", fields=[("cursor", "invalid")])

    filters = {}
    if "booking_model" in request.GET:
        booking_model = request.GET["booking_model"]
        if booking_model not in ("appointment", "capacity"):
            return None, service_problem(
                request, "validation_error", fields=[("booking_model", "invalid")]
            )
        filters["booking_model"] = booking_model

    for bool_key in ("is_active", "is_public"):
        if bool_key in request.GET:
            raw_bool = request.GET[bool_key]
            if raw_bool == "true":
                filters[bool_key] = True
            elif raw_bool == "false":
                filters[bool_key] = False
            else:
                return None, service_problem(
                    request, "validation_error", fields=[(bool_key, "invalid")]
                )

    return (limit, cursor, filters), None


def build_service_page_link(request, limit, cursor, filters):
    if cursor is None:
        return None
    params = {"limit": limit, "cursor": cursor}
    if "booking_model" in filters:
        params["booking_model"] = filters["booking_model"]
    for bool_key in ("is_active", "is_public"):
        if bool_key in filters:
            params[bool_key] = "true" if filters[bool_key] else "false"
    return request.build_absolute_uri("/v1/services?" + urlencode(params))


def parse_provider_body(request):
    data, rejected = _parse_json_body(request, provider_problem)
    if rejected is not None:
        return None, rejected
    return (
        data,
        request.headers.get("If-Match"),
        request.headers.get("Idempotency-Key"),
    ), None


def parse_provider_list_query(request):
    if set(request.GET) - _PROVIDER_QUERY_KEYS or any(
        len(request.GET.getlist(key)) != 1 for key in request.GET
    ):
        return None, provider_problem(request, "validation_error", fields=[("query", "invalid")])

    raw_limit = request.GET.get("limit", "25")
    if not _LIMIT_PATTERN.fullmatch(raw_limit) or not 1 <= int(raw_limit) <= 100:
        return None, provider_problem(request, "validation_error", fields=[("limit", "invalid")])
    limit = int(raw_limit)

    cursor = request.GET.get("cursor")
    if cursor is not None and (not isinstance(cursor, str) or len(cursor) > MAX_CURSOR_LENGTH):
        return None, provider_problem(request, "validation_error", fields=[("cursor", "invalid")])

    filters = {}
    if "is_active" in request.GET:
        raw_bool = request.GET["is_active"]
        if raw_bool == "true":
            filters["is_active"] = True
        elif raw_bool == "false":
            filters["is_active"] = False
        else:
            return None, provider_problem(
                request, "validation_error", fields=[("is_active", "invalid")]
            )
    return (limit, cursor, filters), None


def build_provider_page_link(request, limit, cursor, filters):
    if cursor is None:
        return None
    params = {"limit": limit, "cursor": cursor}
    if "is_active" in filters:
        params["is_active"] = "true" if filters["is_active"] else "false"
    return request.build_absolute_uri("/v1/providers?" + urlencode(params))


def parse_assignment_body(request):
    data, rejected = _parse_json_body(request, assignment_problem)
    if rejected is not None:
        return None, rejected
    return (data, request.headers.get("Idempotency-Key")), None


def parse_assignment_list_query(request):
    if set(request.GET) - _ASSIGNMENT_QUERY_KEYS or any(
        len(request.GET.getlist(key)) != 1 for key in request.GET
    ):
        return None, assignment_problem(request, "validation_error", fields=[("query", "invalid")])

    raw_limit = request.GET.get("limit", "25")
    if not _LIMIT_PATTERN.fullmatch(raw_limit) or not 1 <= int(raw_limit) <= 100:
        return None, assignment_problem(request, "validation_error", fields=[("limit", "invalid")])
    limit = int(raw_limit)

    cursor = request.GET.get("cursor")
    if cursor is not None and (not isinstance(cursor, str) or len(cursor) > MAX_CURSOR_LENGTH):
        return None, assignment_problem(request, "validation_error", fields=[("cursor", "invalid")])

    filters = {}
    for key in ("provider_id", "service_id", "location_id"):
        if key in request.GET:
            raw_id = request.GET[key]
            try:
                parsed = UUID(raw_id)
                if str(parsed) != raw_id:
                    raise ValueError
                filters[key] = parsed
            except ValueError:
                return None, assignment_problem(
                    request, "validation_error", fields=[(key, "invalid")]
                )
    return (limit, cursor, filters), None


def build_assignment_page_link(request, limit, cursor, filters):
    if cursor is None:
        return None
    params = {"limit": limit, "cursor": cursor}
    for key in ("provider_id", "service_id", "location_id"):
        if key in filters:
            params[key] = str(filters[key])
    return request.build_absolute_uri("/v1/provider_assignments?" + urlencode(params))
