"""Strict JSON body, query param, and If-Match parsing for payments APIs."""

import json
import re
from urllib.parse import urlencode
from uuid import UUID

from django.core.exceptions import RequestDataTooBig

from apps.identity.api.transport import unique_object
from apps.payments.api.transport import payment_problem

MAX_BODY_BYTES = 16384
MAX_WEBHOOK_BODY_BYTES = 65536
MAX_CURSOR_LENGTH = 1024
LIMIT_PATTERN = re.compile(r"[0-9]{1,3}", re.ASCII)
IF_MATCH_PATTERN = re.compile(r'^"([1-9][0-9]*)"$', re.ASCII)


def _reject_nonstandard_constant(value):
    raise ValueError(f"Invalid JSON constant: {value}")


def _validate_json_unicode(value):
    pending = [value]
    while pending:
        current = pending.pop()
        if isinstance(current, str):
            if any(0xD800 <= ord(ch) <= 0xDFFF for ch in current):
                raise ValueError("Unpaired surrogate.")
        elif isinstance(current, list):
            pending.extend(current)
        elif isinstance(current, dict):
            pending.extend(current.keys())
            pending.extend(current.values())


def parse_json_body(request, *, max_bytes=MAX_BODY_BYTES, allow_empty=False):
    if allow_empty and not request.META.get("CONTENT_LENGTH"):
        body = request.read(max_bytes + 1)
        if not body:
            return {}, None
    if request.content_type != "application/json":
        return None, payment_problem(request, "unsupported_media_type")
    try:
        length = int(request.META.get("CONTENT_LENGTH") or 0)
        if length < 0:
            return None, payment_problem(request, "validation_error", fields=[("body", "invalid")])
        if length > max_bytes:
            return None, payment_problem(request, "payload_too_large")
        body = request.read(max_bytes + 1)
        if len(body) > max_bytes:
            return None, payment_problem(request, "payload_too_large")
        if allow_empty and not body.strip():
            return {}, None
        data = json.loads(
            body.decode("utf-8"),
            object_pairs_hook=unique_object,
            parse_constant=_reject_nonstandard_constant,
        )
        _validate_json_unicode(data)
    except (ValueError, UnicodeError, RequestDataTooBig, RecursionError):
        return None, payment_problem(request, "validation_error", fields=[("body", "invalid")])
    if not isinstance(data, dict):
        return None, payment_problem(request, "validation_error", fields=[("body", "invalid")])
    return data, None


def read_raw_body(request, *, max_bytes=MAX_WEBHOOK_BODY_BYTES):
    try:
        length = int(request.META.get("CONTENT_LENGTH") or 0)
        if length < 0:
            return None, payment_problem(request, "validation_error", fields=[("body", "invalid")])
        if length > max_bytes:
            return None, payment_problem(request, "payload_too_large")
        raw = request.read(max_bytes + 1)
        if len(raw) > max_bytes:
            return None, payment_problem(request, "payload_too_large")
        return raw, None
    except (ValueError, RequestDataTooBig):
        return None, payment_problem(request, "validation_error", fields=[("body", "invalid")])


def parse_if_match(request) -> tuple[int | None, object | None]:
    raw = request.headers.get("If-Match")
    if raw is None:
        return None, payment_problem(request, "precondition_required")
    match = IF_MATCH_PATTERN.fullmatch(raw.strip())
    if not match:
        return None, payment_problem(request, "validation_error", fields=[("if_match", "invalid")])
    return int(match.group(1)), None


def parse_uuid_param(raw: str, field: str) -> tuple[UUID | None, tuple[str, str] | None]:
    try:
        value = UUID(raw)
        if str(value) != raw:
            raise ValueError
        return value, None
    except (ValueError, TypeError):
        return None, (field, "invalid")


def parse_attempt_list_query(request):
    allowed = {"limit", "cursor", "billing_record_id", "status", "reconciliation_status"}
    if set(request.GET) - allowed or any(len(request.GET.getlist(k)) != 1 for k in request.GET):
        return None, payment_problem(request, "validation_error", fields=[("query", "invalid")])
    raw_limit = request.GET.get("limit", "25")
    if not LIMIT_PATTERN.fullmatch(raw_limit) or not 1 <= int(raw_limit) <= 100:
        return None, payment_problem(request, "validation_error", fields=[("limit", "invalid")])
    cursor = request.GET.get("cursor")
    if cursor is not None and len(cursor) > MAX_CURSOR_LENGTH:
        return None, payment_problem(request, "validation_error", fields=[("cursor", "invalid")])
    filters = {}
    if "billing_record_id" in request.GET:
        parsed_id, err = parse_uuid_param(request.GET["billing_record_id"], "billing_record_id")
        if err:
            return None, payment_problem(request, "validation_error", fields=[err])
        filters["billing_record_id"] = parsed_id
    if "status" in request.GET:
        status = request.GET["status"]
        if status not in ("pending", "succeeded", "failed", "unknown"):
            return None, payment_problem(
                request, "validation_error", fields=[("status", "invalid")]
            )
        filters["status"] = status
    if "reconciliation_status" in request.GET:
        rec = request.GET["reconciliation_status"]
        if rec not in ("none", "late_payment_review_required", "resolved"):
            return None, payment_problem(
                request, "validation_error", fields=[("reconciliation_status", "invalid")]
            )
        filters["reconciliation_status"] = rec
    return (int(raw_limit), cursor, filters), None


def parse_refund_list_query(request):
    allowed = {"limit", "cursor", "payment_attempt_id", "billing_record_id", "status"}
    if set(request.GET) - allowed or any(len(request.GET.getlist(k)) != 1 for k in request.GET):
        return None, payment_problem(request, "validation_error", fields=[("query", "invalid")])
    raw_limit = request.GET.get("limit", "25")
    if not LIMIT_PATTERN.fullmatch(raw_limit) or not 1 <= int(raw_limit) <= 100:
        return None, payment_problem(request, "validation_error", fields=[("limit", "invalid")])
    cursor = request.GET.get("cursor")
    if cursor is not None and len(cursor) > MAX_CURSOR_LENGTH:
        return None, payment_problem(request, "validation_error", fields=[("cursor", "invalid")])
    filters = {}
    for key in ("payment_attempt_id", "billing_record_id"):
        if key in request.GET:
            parsed_id, err = parse_uuid_param(request.GET[key], key)
            if err:
                return None, payment_problem(request, "validation_error", fields=[err])
            filters[key] = parsed_id
    if "status" in request.GET:
        status = request.GET["status"]
        if status not in ("pending", "succeeded", "failed", "unknown"):
            return None, payment_problem(
                request, "validation_error", fields=[("status", "invalid")]
            )
        filters["status"] = status
    return (int(raw_limit), cursor, filters), None


def build_page_link(request, route, limit, cursor, filters):
    if cursor is None:
        return None
    params = {"limit": limit, "cursor": cursor}
    for key, value in filters.items():
        if value is not None:
            params[key] = str(value)
    return request.build_absolute_uri(route + "?" + urlencode(params))
