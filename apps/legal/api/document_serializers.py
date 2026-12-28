from django.core.exceptions import RequestDataTooBig

from apps.legal.api.transport import (
    legal_problem,
    parse_json_body,
    parse_limit_and_cursor,
)

ALLOWED_DOCUMENT_QUERY_KEYS = frozenset({"limit", "cursor", "status"})
ALLOWED_UPLOAD_POST_KEYS = frozenset({"title", "visibility"})
ALLOWED_UPLOAD_FILE_KEYS = frozenset({"file"})

__all__ = [
    "parse_document_list_query",
    "parse_document_upload",
    "parse_json_body",
]


def parse_document_list_query(request):
    if set(request.GET) - ALLOWED_DOCUMENT_QUERY_KEYS or any(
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
    return (limit, cursor, filters), None


def parse_document_upload(request):
    if request.content_type != "multipart/form-data":
        return None, legal_problem(request, "unsupported_media_type")
    try:
        post_data = request.POST
        files_data = request.FILES
    except RequestDataTooBig:
        return None, legal_problem(request, "payload_too_large")
    except Exception:  # noqa: BLE001
        return None, legal_problem(request, "validation_error", fields=[("body", "invalid")])

    if set(post_data.keys()) - ALLOWED_UPLOAD_POST_KEYS:
        return None, legal_problem(request, "validation_error", fields=[("body", "invalid")])
    if any(len(post_data.getlist(key)) != 1 for key in post_data):
        return None, legal_problem(request, "validation_error", fields=[("body", "invalid")])
    if set(files_data.keys()) != ALLOWED_UPLOAD_FILE_KEYS:
        return None, legal_problem(request, "validation_error", fields=[("file", "required")])
    if len(files_data.getlist("file")) != 1:
        return None, legal_problem(request, "validation_error", fields=[("file", "invalid")])

    uploaded = files_data["file"]
    title = post_data.get("title")
    visibility = post_data.get("visibility")
    return (uploaded, title, visibility), None
