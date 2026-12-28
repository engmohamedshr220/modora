from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt

from apps.crm.api.lead_views import _authenticate, _map_error, _reject_get_body, _snapshot_response
from apps.crm.api.serializers import build_page_link, parse_follow_up_query, parse_json_body
from apps.crm.api.transport import crm_problem
from apps.crm.application.follow_ups import FollowUpError
from apps.crm.bootstrap import follow_up_service
from modora.api.pagination import page_envelope
from modora.api.transport import locale_for


def _error(request, error):
    if isinstance(error, FollowUpError):
        extensions = {"allowed_offsets": list(error.offsets)} if error.offsets else None
        return crm_problem(request, error.code, extensions=extensions)
    return _map_error(request, error)


def _localize(request, row):
    if not row["assignee_available"] and locale_for(request) == "ar":
        row["assignee_label"] = "عضو فريق المبيعات"
    return row


def _read_page(request, deal_id=None):
    actor, workspace_id, rejected = _authenticate(
        request, write=False, required_scope="follow_ups:read"
    )
    if rejected is not None:
        return rejected
    rejected = _reject_get_body(request)
    if rejected is not None:
        return rejected
    parsed, rejected = parse_follow_up_query(request, deal_history=deal_id is not None)
    if rejected is not None:
        return rejected
    limit, cursor, filters = parsed
    try:
        page = follow_up_service().list(
            actor, workspace_id, parent_deal_id=deal_id, limit=limit, cursor=cursor, **filters
        )
        route = f"/v1/deals/{deal_id}/follow_ups" if deal_id else "/v1/follow_ups"
        return JsonResponse(
            page_envelope(
                (_localize(request, row) for row in page.results),
                build_page_link(request, route, limit, page.next_cursor, filters),
                build_page_link(request, route, limit, page.previous_cursor, filters),
            )
        )
    except Exception as error:  # noqa: BLE001
        return _error(request, error)


@csrf_exempt
def follow_ups_collection_endpoint(request):
    if request.method != "GET":
        return crm_problem(request, "method_not_allowed", allow="GET")
    return _read_page(request)


@csrf_exempt
def deal_follow_ups_endpoint(request, deal_id):
    if request.method == "GET":
        return _read_page(request, deal_id)
    if request.method != "POST":
        return crm_problem(request, "method_not_allowed", allow="GET, POST")
    actor, workspace_id, rejected = _authenticate(
        request, write=True, required_scope="follow_ups:write"
    )
    if rejected is not None:
        return rejected
    if request.GET:
        return crm_problem(request, "validation_error", fields=[("query", "invalid")])
    data, rejected = parse_json_body(request)
    if rejected is not None:
        return rejected
    try:
        snapshot, replayed = follow_up_service().create(
            actor,
            workspace_id,
            deal_id,
            data,
            idempotency_key=request.headers.get("Idempotency-Key"),
            request_id=request.modora_request_id,
        )
        _localize(request, snapshot.body)
        response = _snapshot_response(snapshot, status=201, replayed=replayed)
        response["Location"] = f"/v1/follow_ups/{snapshot.body['id']}"
        return response
    except Exception as error:  # noqa: BLE001
        return _error(request, error)


@csrf_exempt
def follow_up_detail_endpoint(request, follow_up_id):
    if request.method not in ("GET", "PATCH"):
        return crm_problem(request, "method_not_allowed", allow="GET, PATCH")
    write = request.method == "PATCH"
    actor, workspace_id, rejected = _authenticate(
        request,
        write=write,
        required_scope=("follow_ups:write", "follow_ups:complete") if write else "follow_ups:read",
    )
    if rejected is not None:
        return rejected
    if request.GET:
        return crm_problem(request, "validation_error", fields=[("query", "invalid")])
    if write:
        data, rejected = parse_json_body(request)
    else:
        rejected = _reject_get_body(request)
    if rejected is not None:
        return rejected
    try:
        service = follow_up_service()
        if write:
            snapshot, replayed = service.update(
                actor,
                workspace_id,
                follow_up_id,
                data,
                expected_etag=request.headers.get("If-Match"),
                idempotency_key=request.headers.get("Idempotency-Key"),
                request_id=request.modora_request_id,
            )
        else:
            snapshot, replayed = service.read(actor, workspace_id, follow_up_id), False
        _localize(request, snapshot.body)
        return _snapshot_response(snapshot, replayed=replayed)
    except Exception as error:  # noqa: BLE001
        return _error(request, error)


@csrf_exempt
def follow_up_assignees_endpoint(request, deal_id):
    if request.method != "GET":
        return crm_problem(request, "method_not_allowed", allow="GET")
    actor, workspace_id, rejected = _authenticate(
        request, write=False, required_scope="follow_ups:write"
    )
    if rejected is not None:
        return rejected
    rejected = _reject_get_body(request)
    if rejected is not None:
        return rejected
    parsed, rejected = parse_follow_up_query(request, assignees=True)
    if rejected is not None:
        return rejected
    limit, cursor, _ = parsed
    try:
        rows, next_cursor, _ = follow_up_service().assignees(
            actor, workspace_id, deal_id, limit=limit, cursor=cursor
        )
        route = f"/v1/deals/{deal_id}/follow_up_assignees"
        return JsonResponse(
            page_envelope(rows, build_page_link(request, route, limit, next_cursor, {}), None)
        )
    except Exception as error:  # noqa: BLE001
        return _error(request, error)
