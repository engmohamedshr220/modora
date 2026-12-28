from uuid import UUID

from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt

from apps.crm.api.lead_views import (
    _authenticate,
    _map_error,
    _reject_get_body,
    _snapshot_response,
)
from apps.crm.api.serializers import build_page_link, parse_deal_list_query, parse_json_body
from apps.crm.api.transport import crm_problem
from apps.crm.bootstrap import deal_service
from modora.api.pagination import page_envelope


def _route_id(raw):
    try:
        value = UUID(raw)
        return value if str(value) == raw else None
    except (ValueError, TypeError):
        return None


def _write_error(request, error):
    from apps.crm.application.deals import (
        DealAlreadyExists,
        InvalidStateTransition,
        LeadScopeInactive,
    )

    if isinstance(error, DealAlreadyExists):
        return crm_problem(
            request, "deal_already_exists", extensions={"deal_id": str(error.deal_id)}
        )
    if isinstance(error, LeadScopeInactive):
        return crm_problem(request, "lead_scope_inactive")
    if isinstance(error, InvalidStateTransition):
        return crm_problem(request, "invalid_state_transition")
    return _map_error(request, error)


@csrf_exempt
def deals_collection_endpoint(request):
    if request.method != "GET":
        return crm_problem(request, "method_not_allowed", allow="GET")
    actor, workspace_id, rejected = _authenticate(request, write=False, required_scope="deals:read")
    if rejected is not None:
        return rejected
    rejected = _reject_get_body(request)
    if rejected is not None:
        return rejected
    parsed, rejected = parse_deal_list_query(request)
    if rejected is not None:
        return rejected
    limit, cursor, filters = parsed
    try:
        page = deal_service().list(
            actor, workspace_id, limit=limit, cursor=cursor, stage=filters.get("stage")
        )
        return JsonResponse(
            page_envelope(
                page.results,
                build_page_link(request, "/v1/deals", limit, page.next_cursor, filters),
                None,
            )
        )
    except Exception as error:  # noqa: BLE001
        return _write_error(request, error)


@csrf_exempt
def deal_conversion_endpoint(request, lead_id):
    if request.method != "POST":
        return crm_problem(request, "method_not_allowed", allow="POST")
    actor, workspace_id, rejected = _authenticate(request, write=True, required_scope="deals:write")
    if rejected is not None:
        return rejected
    if request.GET:
        return crm_problem(request, "validation_error", fields=[("query", "invalid")])
    data, rejected = parse_json_body(request)
    if rejected is not None:
        return rejected
    parsed_id = _route_id(str(lead_id))
    if parsed_id is None:
        return crm_problem(request, "not_found")
    try:
        snapshot, replayed = deal_service().convert(
            actor,
            workspace_id,
            parsed_id,
            data,
            idempotency_key=request.headers.get("Idempotency-Key"),
            request_id=request.modora_request_id,
        )
        response = _snapshot_response(snapshot, status=201, replayed=replayed)
        response["Location"] = f"/v1/deals/{snapshot.body['id']}"
        return response
    except Exception as error:  # noqa: BLE001
        return _write_error(request, error)


@csrf_exempt
def deal_detail_endpoint(request, deal_id):
    if request.method != "GET":
        return crm_problem(request, "method_not_allowed", allow="GET")
    actor, workspace_id, rejected = _authenticate(request, write=False, required_scope="deals:read")
    if rejected is not None:
        return rejected
    if request.GET:
        return crm_problem(request, "validation_error", fields=[("query", "invalid")])
    rejected = _reject_get_body(request)
    if rejected is not None:
        return rejected
    try:
        return _snapshot_response(deal_service().read(actor, workspace_id, deal_id))
    except Exception as error:  # noqa: BLE001
        return _write_error(request, error)


@csrf_exempt
def deal_activity_endpoint(request, deal_id):
    if request.method != "GET":
        return crm_problem(request, "method_not_allowed", allow="GET")
    actor, workspace_id, rejected = _authenticate(request, write=False, required_scope="deals:read")
    if rejected is not None:
        return rejected
    rejected = _reject_get_body(request)
    if rejected is not None:
        return rejected
    parsed, rejected = parse_deal_list_query(request, activity=True)
    if rejected is not None:
        return rejected
    limit, cursor, filters = parsed
    try:
        page = deal_service().activity(actor, workspace_id, deal_id, limit=limit, cursor=cursor)
        route = f"/v1/deals/{deal_id}/activity"
        return JsonResponse(
            page_envelope(
                page.results,
                build_page_link(request, route, limit, page.next_cursor, filters),
                None,
            )
        )
    except Exception as error:  # noqa: BLE001
        return _write_error(request, error)


@csrf_exempt
def deal_stage_endpoint(request, deal_id):
    if request.method != "PATCH":
        return crm_problem(request, "method_not_allowed", allow="PATCH")
    actor, workspace_id, rejected = _authenticate(request, write=True, required_scope="deals:write")
    if rejected is not None:
        return rejected
    if request.GET:
        return crm_problem(request, "validation_error", fields=[("query", "invalid")])
    data, rejected = parse_json_body(request)
    if rejected is not None:
        return rejected
    try:
        snapshot, replayed = deal_service().move(
            actor,
            workspace_id,
            deal_id,
            data,
            expected_etag=request.headers.get("If-Match"),
            idempotency_key=request.headers.get("Idempotency-Key"),
            request_id=request.modora_request_id,
        )
        return _snapshot_response(snapshot, replayed=replayed)
    except Exception as error:  # noqa: BLE001
        return _write_error(request, error)
