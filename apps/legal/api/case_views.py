from django.http import HttpResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt

from apps.legal.api.case_serializers import parse_case_list_query, parse_json_body
from apps.legal.api.transport import (
    authenticate_legal_request,
    legal_problem,
    map_legal_error,
    reject_body,
    snapshot_response,
)
from apps.legal.bootstrap import case_service

LEGAL_CASES_READ = "legal_cases:read"
LEGAL_CASES_WRITE = "legal_cases:write"


@csrf_exempt
def cases_collection_endpoint(request):
    if request.method not in ("GET", "POST"):
        return legal_problem(request, "method_not_allowed", allow="GET, POST")
    write = request.method == "POST"
    actor, workspace_id, rejected = authenticate_legal_request(
        request,
        required_scope=LEGAL_CASES_WRITE if write else LEGAL_CASES_READ,
        write=write,
    )
    if rejected is not None:
        return rejected
    if request.method == "GET":
        rejected = reject_body(request)
        if rejected is not None:
            return rejected
        parsed, rejected = parse_case_list_query(request)
        if rejected is not None:
            return rejected
        limit, cursor, filters = parsed
        try:
            page = case_service().list_cases(
                actor, workspace_id, limit=limit, cursor=cursor, filters=filters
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
        snapshot, replayed = case_service().create_case(
            actor,
            workspace_id,
            data,
            idempotency_key=request.headers.get("Idempotency-Key"),
            request_id=request.modora_request_id,
        )
        return snapshot_response(
            snapshot,
            status=201,
            replayed=replayed,
            location=f"/v1/cases/{snapshot.body['id']}",
        )
    except Exception as error:  # noqa: BLE001
        return map_legal_error(request, error)


@csrf_exempt
def case_detail_endpoint(request, case_id):
    if request.method not in ("GET", "PATCH"):
        return legal_problem(request, "method_not_allowed", allow="GET, PATCH")
    write = request.method == "PATCH"
    actor, workspace_id, rejected = authenticate_legal_request(
        request,
        required_scope=LEGAL_CASES_WRITE if write else LEGAL_CASES_READ,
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
            return snapshot_response(case_service().get_case(actor, workspace_id, case_id))
        except Exception as error:  # noqa: BLE001
            return map_legal_error(request, error)

    data, rejected = parse_json_body(request)
    if rejected is not None:
        return rejected
    try:
        snapshot = case_service().update_case(
            actor,
            workspace_id,
            case_id,
            data,
            expected_etag=request.headers.get("If-Match"),
            request_id=request.modora_request_id,
        )
        return snapshot_response(snapshot, status=200)
    except Exception as error:  # noqa: BLE001
        return map_legal_error(request, error)


@csrf_exempt
def case_action_endpoint(request, case_id, *, action):
    if request.method != "POST":
        return legal_problem(request, "method_not_allowed", allow="POST")
    actor, workspace_id, rejected = authenticate_legal_request(
        request,
        required_scope=LEGAL_CASES_WRITE,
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
        snapshot, replayed = case_service().transition_case(
            actor,
            workspace_id,
            case_id,
            action,
            expected_etag=request.headers.get("If-Match"),
            idempotency_key=request.headers.get("Idempotency-Key"),
            request_id=request.modora_request_id,
        )
        return snapshot_response(snapshot, status=200, replayed=replayed)
    except Exception as error:  # noqa: BLE001
        return map_legal_error(request, error)


@csrf_exempt
def case_parties_collection_endpoint(request, case_id):
    if request.method not in ("GET", "POST"):
        return legal_problem(request, "method_not_allowed", allow="GET, POST")
    write = request.method == "POST"
    actor, workspace_id, rejected = authenticate_legal_request(
        request,
        required_scope=LEGAL_CASES_WRITE if write else LEGAL_CASES_READ,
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
            items = case_service().list_parties(actor, workspace_id, case_id)
            return JsonResponse({"items": items})
        except Exception as error:  # noqa: BLE001
            return map_legal_error(request, error)

    data, rejected = parse_json_body(request)
    if rejected is not None:
        return rejected
    try:
        party, replayed = case_service().add_party(
            actor,
            workspace_id,
            case_id,
            data,
            idempotency_key=request.headers.get("Idempotency-Key"),
            request_id=request.modora_request_id,
        )
        response = JsonResponse(party, status=201)
        if replayed:
            response["Idempotent-Replayed"] = "true"
        return response
    except Exception as error:  # noqa: BLE001
        return map_legal_error(request, error)


@csrf_exempt
def case_party_detail_endpoint(request, case_id, party_id):
    if request.method not in ("PATCH", "DELETE"):
        return legal_problem(request, "method_not_allowed", allow="PATCH, DELETE")
    actor, workspace_id, rejected = authenticate_legal_request(
        request,
        required_scope=LEGAL_CASES_WRITE,
        write=True,
    )
    if rejected is not None:
        return rejected
    if request.GET:
        return legal_problem(request, "validation_error", fields=[("query", "invalid")])
    if request.method == "DELETE":
        rejected = reject_body(request)
        if rejected is not None:
            return rejected
        try:
            case_service().remove_party(
                actor,
                workspace_id,
                case_id,
                party_id,
                request_id=request.modora_request_id,
            )
            return HttpResponse(status=204)
        except Exception as error:  # noqa: BLE001
            return map_legal_error(request, error)

    data, rejected = parse_json_body(request)
    if rejected is not None:
        return rejected
    try:
        party = case_service().update_party(
            actor,
            workspace_id,
            case_id,
            party_id,
            data,
            request_id=request.modora_request_id,
        )
        return JsonResponse(party, status=200)
    except Exception as error:  # noqa: BLE001
        return map_legal_error(request, error)
