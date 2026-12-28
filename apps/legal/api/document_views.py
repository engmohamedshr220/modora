from django.http import HttpResponse, JsonResponse, StreamingHttpResponse
from django.views.decorators.csrf import csrf_exempt

from apps.legal.api.document_serializers import (
    parse_document_list_query,
    parse_document_upload,
    parse_json_body,
)
from apps.legal.api.transport import (
    authenticate_legal_request,
    legal_problem,
    map_legal_error,
    reject_body,
    snapshot_response,
)
from apps.legal.bootstrap import document_service

LEGAL_DOCS_READ = "legal_documents:read"
LEGAL_DOCS_WRITE = "legal_documents:write"


@csrf_exempt
def case_documents_collection_endpoint(request, case_id):
    if request.method not in ("GET", "POST"):
        return legal_problem(request, "method_not_allowed", allow="GET, POST")
    write = request.method == "POST"
    actor, workspace_id, rejected = authenticate_legal_request(
        request,
        required_scope=LEGAL_DOCS_WRITE if write else LEGAL_DOCS_READ,
        write=write,
    )
    if rejected is not None:
        return rejected
    if request.method == "GET":
        rejected = reject_body(request)
        if rejected is not None:
            return rejected
        parsed, rejected = parse_document_list_query(request)
        if rejected is not None:
            return rejected
        limit, cursor, filters = parsed
        try:
            page = document_service().list_documents(
                actor, workspace_id, case_id, limit=limit, cursor=cursor, filters=filters
            )
            return JsonResponse({"items": page.items, "next_cursor": page.next_cursor})
        except Exception as error:  # noqa: BLE001
            return map_legal_error(request, error)

    if request.GET:
        return legal_problem(request, "validation_error", fields=[("query", "invalid")])
    parsed_upload, rejected = parse_document_upload(request)
    if rejected is not None:
        return rejected
    uploaded, raw_title, raw_visibility = parsed_upload
    try:
        snapshot, replayed = document_service().upload_document(
            actor,
            workspace_id,
            case_id,
            raw_title=raw_title,
            raw_visibility=raw_visibility,
            raw_filename=uploaded.name,
            raw_content_type=getattr(uploaded, "content_type", None),
            declared_size=getattr(uploaded, "size", None),
            chunks=uploaded.chunks(),
            idempotency_key=request.headers.get("Idempotency-Key"),
            request_id=request.modora_request_id,
        )
        return snapshot_response(
            snapshot,
            status=201,
            replayed=replayed,
            location=f"/v1/cases/{case_id}/documents/{snapshot.body['id']}",
        )
    except Exception as error:  # noqa: BLE001
        return map_legal_error(request, error)


@csrf_exempt
def case_document_detail_endpoint(request, case_id, document_id):
    if request.method not in ("GET", "PATCH"):
        return legal_problem(request, "method_not_allowed", allow="GET, PATCH")
    write = request.method == "PATCH"
    actor, workspace_id, rejected = authenticate_legal_request(
        request,
        required_scope=LEGAL_DOCS_WRITE if write else LEGAL_DOCS_READ,
        write=write,
    )
    if rejected is not None:
        return rejected
    if request.GET:
        return legal_problem(request, "validation_error", fields=[("query", "invalid")])
    if request.method == "GET":
        rejected = reject_body(request)
        if rejected is not None:
            return rejected
        try:
            return snapshot_response(
                document_service().get_document(actor, workspace_id, case_id, document_id)
            )
        except Exception as error:  # noqa: BLE001
            return map_legal_error(request, error)

    data, rejected = parse_json_body(request)
    if rejected is not None:
        return rejected
    try:
        snapshot = document_service().update_document(
            actor,
            workspace_id,
            case_id,
            document_id,
            data,
            expected_etag=request.headers.get("If-Match"),
            request_id=request.modora_request_id,
        )
        return snapshot_response(snapshot, status=200)
    except Exception as error:  # noqa: BLE001
        return map_legal_error(request, error)


@csrf_exempt
def case_document_download_endpoint(request, case_id, document_id):
    if request.method != "GET":
        return legal_problem(request, "method_not_allowed", allow="GET")
    actor, workspace_id, rejected = authenticate_legal_request(
        request,
        required_scope=LEGAL_DOCS_READ,
        write=False,
    )
    if rejected is not None:
        return rejected
    if request.GET:
        return legal_problem(request, "validation_error", fields=[("query", "invalid")])
    rejected = reject_body(request)
    if rejected is not None:
        return rejected
    try:
        payload = document_service().download_document(actor, workspace_id, case_id, document_id)
    except Exception as error:  # noqa: BLE001
        return map_legal_error(request, error)

    response = StreamingHttpResponse(
        payload.stream.chunks,
        content_type=payload.content_type,
        status=200,
    )
    response["Content-Disposition"] = payload.content_disposition
    response["X-Content-Type-Options"] = "nosniff"
    response["Cache-Control"] = "private, no-store"
    response["Content-Length"] = str(payload.size_bytes)
    return response


@csrf_exempt
def case_document_archive_endpoint(request, case_id, document_id):
    if request.method != "POST":
        return legal_problem(request, "method_not_allowed", allow="POST")
    actor, workspace_id, rejected = authenticate_legal_request(
        request,
        required_scope=LEGAL_DOCS_WRITE,
        write=True,
    )
    if rejected is not None:
        return rejected
    if request.GET:
        return legal_problem(request, "validation_error", fields=[("query", "invalid")])
    rejected = reject_body(request)
    if rejected is not None:
        return rejected
    try:
        snapshot = document_service().archive_document(
            actor,
            workspace_id,
            case_id,
            document_id,
            expected_etag=request.headers.get("If-Match"),
            request_id=request.modora_request_id,
        )
        return snapshot_response(snapshot, status=200)
    except Exception as error:  # noqa: BLE001
        return map_legal_error(request, error)


@csrf_exempt
def case_document_grants_collection_endpoint(request, case_id, document_id):
    if request.method not in ("GET", "POST"):
        return legal_problem(request, "method_not_allowed", allow="GET, POST")
    write = request.method == "POST"
    actor, workspace_id, rejected = authenticate_legal_request(
        request,
        required_scope=LEGAL_DOCS_WRITE if write else LEGAL_DOCS_READ,
        write=write,
    )
    if rejected is not None:
        return rejected
    if request.GET:
        return legal_problem(request, "validation_error", fields=[("query", "invalid")])
    if request.method == "GET":
        rejected = reject_body(request)
        if rejected is not None:
            return rejected
        try:
            items = document_service().list_grants(actor, workspace_id, case_id, document_id)
            return JsonResponse({"items": items})
        except Exception as error:  # noqa: BLE001
            return map_legal_error(request, error)

    data, rejected = parse_json_body(request)
    if rejected is not None:
        return rejected
    try:
        grant = document_service().create_grant(
            actor,
            workspace_id,
            case_id,
            document_id,
            data,
            request_id=request.modora_request_id,
        )
        return JsonResponse(grant, status=201)
    except Exception as error:  # noqa: BLE001
        return map_legal_error(request, error)


@csrf_exempt
def case_document_grant_detail_endpoint(request, case_id, document_id, grant_id):
    if request.method != "DELETE":
        return legal_problem(request, "method_not_allowed", allow="DELETE")
    actor, workspace_id, rejected = authenticate_legal_request(
        request,
        required_scope=LEGAL_DOCS_WRITE,
        write=True,
    )
    if rejected is not None:
        return rejected
    if request.GET:
        return legal_problem(request, "validation_error", fields=[("query", "invalid")])
    rejected = reject_body(request)
    if rejected is not None:
        return rejected
    try:
        document_service().revoke_grant(
            actor,
            workspace_id,
            case_id,
            document_id,
            grant_id,
            request_id=request.modora_request_id,
        )
        return HttpResponse(status=204)
    except Exception as error:  # noqa: BLE001
        return map_legal_error(request, error)
