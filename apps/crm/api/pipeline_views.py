from django.views.decorators.csrf import csrf_exempt

from apps.crm.api.lead_views import _authenticate, _map_error, _reject_get_body, _snapshot_response
from apps.crm.api.serializers import parse_json_body
from apps.crm.api.transport import crm_problem
from apps.crm.bootstrap import pipeline_service


@csrf_exempt
def pipeline_endpoint(request):
    if request.method not in ("GET", "PUT"):
        return crm_problem(request, "method_not_allowed", allow="GET, PUT")
    write = request.method == "PUT"
    required = "pipeline:write" if write else "deals:read"
    actor, workspace_id, rejected = _authenticate(request, write=write, required_scope=required)
    if rejected is not None:
        return rejected
    if request.method == "GET":
        rejected = _reject_get_body(request)
        if rejected is not None:
            return rejected
        if request.GET:
            return crm_problem(request, "validation_error", fields=[("query", "invalid")])
        try:
            return _snapshot_response(pipeline_service().read(actor, workspace_id))
        except Exception as error:  # noqa: BLE001
            return _map_pipeline_error(request, error)

    if request.GET:
        return crm_problem(request, "validation_error", fields=[("query", "invalid")])
    data, rejected = parse_json_body(request, max_bytes=128 * 1024)
    if rejected is not None:
        return rejected
    try:
        snapshot, replayed = pipeline_service().update(
            actor,
            workspace_id,
            data,
            expected_etag=request.headers.get("If-Match"),
            idempotency_key=request.headers.get("Idempotency-Key"),
            request_id=request.modora_request_id,
        )
        return _snapshot_response(snapshot, replayed=replayed)
    except Exception as error:  # noqa: BLE001
        return _map_pipeline_error(request, error)


def _map_pipeline_error(request, error):
    from apps.crm.application.pipeline import StageOccupied

    if isinstance(error, StageOccupied):
        return crm_problem(request, "stage_occupied", extensions={"stage_code": error.stage_code})
    return _map_error(request, error)
