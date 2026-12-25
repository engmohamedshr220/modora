import json
import re

from django.core.exceptions import RequestDataTooBig

from apps.identity.api.transport import unique_object
from apps.workspaces.api.transport import workspace_problem

KEY = re.compile(r"[\x21-\x2b\x2d-\x7e]{1,255}", re.ASCII)


def parse_create(request):
    key = request.headers.get("Idempotency-Key", "")
    if not KEY.fullmatch(key):
        return None, workspace_problem(
            request, "validation_error", fields=[("idempotency_key", "invalid")]
        )
    try:
        length = int(request.META.get("CONTENT_LENGTH") or 0)
        if length < 0:
            raise ValueError
        if length > 2048:
            return None, workspace_problem(request, "payload_too_large")
        body = request.read(2049)
        if len(body) > 2048:
            return None, workspace_problem(request, "payload_too_large")
        data = json.loads(body.decode("utf-8"), object_pairs_hook=unique_object)
    except (ValueError, UnicodeError, RequestDataTooBig, RecursionError):
        return None, workspace_problem(request, "validation_error", fields=[("body", "invalid")])
    if not isinstance(data, dict) or set(data) - {"name", "default_locale"}:
        return None, workspace_problem(request, "validation_error", fields=[("body", "invalid")])
    errors = [
        (field, "required" if field not in data else "invalid")
        for field in ("name", "default_locale")
        if not isinstance(data.get(field), str)
    ]
    if errors:
        return None, workspace_problem(request, "validation_error", fields=errors)
    return (data["name"], data["default_locale"], key), None


def parse_settings(request):
    from datetime import datetime
    from uuid import UUID

    if request.content_type != "application/json":
        return None, workspace_problem(request, "unsupported_media_type")
    tag = request.headers.get("If-Match")
    if tag is None:
        return None, workspace_problem(request, "precondition_required")
    match = re.fullmatch(
        r'"workspace-v1:([0-9a-f-]{36}):(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?Z)"',
        tag,
        re.ASCII,
    )
    try:
        if not match or str(UUID(match[1])) != match[1]:
            raise ValueError
        datetime.fromisoformat(match[2])
    except ValueError:
        return None, workspace_problem(
            request, "validation_error", fields=[("if_match", "invalid")]
        )
    try:
        length = int(request.META.get("CONTENT_LENGTH") or 0)
        if length < 0:
            raise ValueError
        if length > 2048:
            return None, workspace_problem(request, "payload_too_large")
        body = request.read(2049)
        if len(body) > 2048:
            return None, workspace_problem(request, "payload_too_large")
        data = json.loads(body.decode("utf-8"), object_pairs_hook=unique_object)
    except (ValueError, UnicodeError, RequestDataTooBig, RecursionError):
        return None, workspace_problem(request, "validation_error", fields=[("body", "invalid")])
    fields = ("default_locale", "currency", "time_zone")
    if not isinstance(data, dict) or not data or set(data) - set(fields):
        return None, workspace_problem(request, "validation_error", fields=[("body", "invalid")])
    errors = [
        (field, "invalid") for field in fields if field in data and not isinstance(data[field], str)
    ]
    if errors:
        return None, workspace_problem(request, "validation_error", fields=errors)
    return (data, tag), None


def parse_onboarding_json(request, *, max_bytes=16384):
    if request.content_type != "application/json":
        return None, workspace_problem(request, "unsupported_media_type")
    try:
        length = int(request.META.get("CONTENT_LENGTH") or 0)
        if length < 0:
            raise ValueError
        if length > max_bytes:
            return None, workspace_problem(request, "payload_too_large")
        body = request.read(max_bytes + 1)
        if len(body) > max_bytes:
            return None, workspace_problem(request, "payload_too_large")
        data = json.loads(body.decode("utf-8"), object_pairs_hook=unique_object)
    except (ValueError, UnicodeError, RequestDataTooBig, RecursionError):
        return None, workspace_problem(request, "validation_error", fields=[("body", "invalid")])
    if not isinstance(data, dict):
        return None, workspace_problem(request, "validation_error", fields=[("body", "invalid")])
    return (
        data,
        request.headers.get("If-Match"),
        request.headers.get("Idempotency-Key"),
    ), None
