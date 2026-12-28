from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt

from apps.legal.api.task_serializers import (
    parse_case_task_list_query,
    parse_json_body,
    parse_workspace_task_list_query,
)
from apps.legal.api.transport import (
    authenticate_legal_request,
    legal_problem,
    map_legal_error,
    reject_body,
    snapshot_response,
)
from apps.legal.bootstrap import task_service

LEGAL_TASKS_READ = "legal_tasks:read"
LEGAL_TASKS_WRITE = "legal_tasks:write"


@csrf_exempt
def case_tasks_collection_endpoint(request, case_id):
    if request.method not in ("GET", "POST"):
        return legal_problem(request, "method_not_allowed", allow="GET, POST")
    write = request.method == "POST"
    actor, workspace_id, rejected = authenticate_legal_request(
        request,
        required_scope=LEGAL_TASKS_WRITE if write else LEGAL_TASKS_READ,
        write=write,
    )
    if rejected is not None:
        return rejected
    if request.method == "GET":
        rejected = reject_body(request)
        if rejected is not None:
            return rejected
        parsed, rejected = parse_case_task_list_query(request)
        if rejected is not None:
            return rejected
        limit, cursor, filters = parsed
        try:
            page = task_service().list_case_tasks(
                actor, workspace_id, case_id, limit=limit, cursor=cursor, filters=filters
            )
            return JsonResponse({"items": page.items, "next_cursor": page.next_cursor})
        except Exception as error:  # noqa: BLE001
            return map_legal_error(request, error)

    if request.GET:
        return legal_problem(request, "validation_error", fields=[("query", "invalid")])
    data, rejected = parse_json_body(request)
    if rejected is not None:
        return rejected
    try:
        snapshot, replayed = task_service().create_task(
            actor,
            workspace_id,
            case_id,
            data,
            idempotency_key=request.headers.get("Idempotency-Key"),
            request_id=request.modora_request_id,
        )
        return snapshot_response(
            snapshot,
            status=201,
            replayed=replayed,
            location=f"/v1/case_tasks/{snapshot.body['id']}",
        )
    except Exception as error:  # noqa: BLE001
        return map_legal_error(request, error)


@csrf_exempt
def workspace_case_tasks_endpoint(request):
    if request.method != "GET":
        return legal_problem(request, "method_not_allowed", allow="GET")
    actor, workspace_id, rejected = authenticate_legal_request(
        request,
        required_scope=LEGAL_TASKS_READ,
        write=False,
    )
    if rejected is not None:
        return rejected
    rejected = reject_body(request)
    if rejected is not None:
        return rejected
    parsed, rejected = parse_workspace_task_list_query(request)
    if rejected is not None:
        return rejected
    limit, cursor, filters = parsed
    try:
        page = task_service().list_workspace_tasks(
            actor, workspace_id, limit=limit, cursor=cursor, filters=filters
        )
        return JsonResponse({"items": page.items, "next_cursor": page.next_cursor})
    except Exception as error:  # noqa: BLE001
        return map_legal_error(request, error)


@csrf_exempt
def case_task_detail_endpoint(request, task_id):
    if request.method not in ("GET", "PATCH"):
        return legal_problem(request, "method_not_allowed", allow="GET, PATCH")
    write = request.method == "PATCH"
    actor, workspace_id, rejected = authenticate_legal_request(
        request,
        required_scope=LEGAL_TASKS_WRITE if write else LEGAL_TASKS_READ,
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
            return snapshot_response(task_service().get_task(actor, workspace_id, task_id))
        except Exception as error:  # noqa: BLE001
            return map_legal_error(request, error)

    data, rejected = parse_json_body(request)
    if rejected is not None:
        return rejected
    try:
        snapshot = task_service().update_task(
            actor,
            workspace_id,
            task_id,
            data,
            expected_etag=request.headers.get("If-Match"),
            request_id=request.modora_request_id,
        )
        return snapshot_response(snapshot, status=200)
    except Exception as error:  # noqa: BLE001
        return map_legal_error(request, error)


@csrf_exempt
def case_task_action_endpoint(request, task_id, *, action):
    if request.method != "POST":
        return legal_problem(request, "method_not_allowed", allow="POST")
    actor, workspace_id, rejected = authenticate_legal_request(
        request,
        required_scope=LEGAL_TASKS_WRITE,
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
        snapshot, replayed = task_service().transition_task(
            actor,
            workspace_id,
            task_id,
            action,
            expected_etag=request.headers.get("If-Match"),
            idempotency_key=request.headers.get("Idempotency-Key"),
            request_id=request.modora_request_id,
        )
        return snapshot_response(snapshot, status=200, replayed=replayed)
    except Exception as error:  # noqa: BLE001
        return map_legal_error(request, error)
