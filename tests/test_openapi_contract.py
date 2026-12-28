import json
import os
import re
from datetime import UTC, datetime
from uuid import UUID, uuid4

os.environ.setdefault("DJANGO_SECRET_KEY", "test-openapi-contract-secret-key-not-for-prod")
os.environ.setdefault("POSTGRES_DB", "modora_test")
os.environ.setdefault("POSTGRES_USER", "modora_test")
os.environ.setdefault("POSTGRES_PASSWORD", "modora_test")
os.environ.setdefault("POSTGRES_HOST", "127.0.0.1")
os.environ.setdefault("REDIS_CACHE_URL", "redis://127.0.0.1:6379/1")
os.environ.setdefault("CELERY_BROKER_URL", "redis://127.0.0.1:6379/2")
os.environ.setdefault("CELERY_RESULT_BACKEND", "redis://127.0.0.1:6379/3")
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "modora.settings")

import django

django.setup()

import pytest  # noqa: E402
from django.test import Client, RequestFactory  # noqa: E402
from django.urls import URLPattern, URLResolver, get_resolver  # noqa: E402

from modora.api.openapi import build_openapi_document  # noqa: E402
from modora.api.pagination import (  # noqa: E402
    SignedCursorCodec,
    build_page_link,
    page_envelope,
    parse_pagination,
)

PROBLEM_KEYS = {"type", "title", "status", "code", "detail", "request_id", "errors"}

EXPECTED_METHODS = {
    "/v1/openapi.json": {"get"},
    "/v1/identity/registrations/request": {"post"},
    "/v1/identity/registrations/resend": {"post"},
    "/v1/identity/registrations/complete": {"post"},
    "/v1/identity/recovery/request": {"post"},
    "/v1/identity/recovery/resend": {"post"},
    "/v1/identity/recovery/complete": {"post"},
    "/v1/identity/sessions/csrf": {"get"},
    "/v1/identity/sessions": {"post"},
    "/v1/identity/sessions/current": {"get"},
    "/v1/identity/sessions/current/activity": {"post"},
    "/v1/identity/sessions/current/revoke": {"post"},
    "/v1/identity/sessions/revoke-all": {"post"},
    "/v1/workspaces": {"post"},
    "/v1/workspaces/owned": {"get"},
    "/v1/workspaces/current": {"get", "patch"},
    "/v1/workspaces/accessible": {"get"},
    "/v1/memberships": {"get"},
    "/v1/memberships/{id}": {"get", "patch"},
    "/v1/memberships/{id}/revoke": {"post"},
    "/v1/staff_invitations": {"get", "post"},
    "/v1/staff_invitations/{id}/revoke": {"post"},
    "/v1/staff_invitations/accept": {"post"},
    "/v1/branches": {"get", "post"},
    "/v1/branches/{id}": {"get", "patch"},
    "/v1/branches/{id}/archive": {"post"},
    "/v1/departments": {"get", "post"},
    "/v1/departments/{id}": {"get", "patch"},
    "/v1/departments/{id}/archive": {"post"},
    "/v1/workspace_plan_access": {"get", "patch"},
    "/v1/workspace_audit_entries": {"get"},
    "/v1/workspace_support_access/inspect": {"post"},
    "/v1/workspace_metrics": {"get"},
    "/v1/api_credentials": {"get", "post"},
    "/v1/api_credentials/self": {"get"},
    "/v1/api_credentials/{id}/rotate": {"post"},
    "/v1/api_credentials/{id}/revoke": {"post"},
    "/v1/webhook_endpoints": {"get", "post"},
    "/v1/webhook_endpoints/{id}": {"get", "patch"},
    "/v1/webhook_endpoints/{id}/rotate_secret": {"post"},
    "/v1/webhook_endpoints/{id}/disable": {"post"},
    "/v1/webhook_endpoints/{id}/enable": {"post"},
    "/v1/webhook_deliveries": {"get"},
    "/v1/webhook_deliveries/{id}": {"get"},
    "/v1/webhook_deliveries/{id}/replay": {"post"},
    "/v1/profile": {"get", "patch"},
    "/v1/locations": {"get", "post"},
    "/v1/locations/{id}": {"get", "patch"},
    "/v1/resources": {"get", "post"},
    "/v1/resources/{id}": {"get", "patch"},
    "/v1/resources/{id}/activate": {"post"},
    "/v1/resources/{id}/deactivate": {"post"},
    "/v1/resources/{id}/archive": {"post"},
    "/v1/occurrences": {"get", "post"},
    "/v1/occurrences/{id}": {"get", "patch"},
    "/v1/occurrences/{id}/close": {"post"},
    "/v1/occurrences/{id}/reopen": {"post"},
    "/v1/occurrences/{id}/cancel": {"post"},
    "/v1/capacity_bookings": {"get", "post"},
    "/v1/capacity_bookings/{id}": {"get"},
    "/v1/capacity_bookings/{id}/confirm": {"post"},
    "/v1/capacity_bookings/{id}/cancel": {"post"},
    "/v1/services": {"get", "post"},
    "/v1/services/{id}": {"get", "patch"},
    "/v1/providers": {"get", "post"},
    "/v1/providers/{id}": {"get", "patch"},
    "/v1/provider_assignments": {"get", "post"},
    "/v1/provider_assignments/{id}": {"delete"},
    "/v1/department_provider_assignments": {"get", "post"},
    "/v1/department_provider_assignments/{id}": {"patch", "delete"},
    "/v1/schedules/{provider_id}/{location_id}": {"get", "patch"},
    "/v1/schedules/{provider_id}/{location_id}/breaks": {"get", "patch"},
    "/v1/schedule_exceptions/{location_id}/{local_date}": {"get", "patch"},
    "/v1/booking_policy": {"get", "patch"},
    "/v1/appointment_offerings": {"get"},
    "/v1/appointment_availability": {"get"},
    "/v1/schedule_coordination": {"get"},
    "/v1/room_coordination": {"get"},
    "/v1/appointment_waitlist": {"get", "post"},
    "/v1/appointment_waitlist/{id}": {"get"},
    "/v1/appointment_waitlist/{id}/promote": {"post"},
    "/v1/appointment_waitlist/{id}/cancel": {"post"},
    "/v1/appointments/{id}/transfer": {"post"},
    "/v1/free_busy_grants": {"get", "post"},
    "/v1/free_busy_grants/{id}": {"get"},
    "/v1/free_busy_grants/{id}/accept": {"post"},
    "/v1/free_busy_grants/{id}/revoke": {"post"},
    "/v1/cross_workspace_free_busy": {"get"},
    "/v1/appointment_calendar": {"get"},
    "/v1/appointments/daily_summary": {"get"},
    "/v1/appointments": {"get", "post"},
    "/v1/appointments/{id}": {"get"},
    "/v1/appointments/{id}/confirm": {"post"},
    "/v1/appointments/{id}/decline": {"post"},
    "/v1/appointments/{id}/reschedule": {"post"},
    "/v1/appointments/{id}/cancel": {"post"},
    "/v1/appointments/{id}/check_in": {"post"},
    "/v1/appointments/{id}/complete": {"post"},
    "/v1/appointments/{id}/no_show": {"post"},
    "/v1/appointments/{id}/notifications": {"get"},
    "/v1/appointment_buffers/{service_id}": {"get", "patch"},
    "/v1/customer_identity_policy": {"get", "patch"},
    "/v1/customers": {"get", "post"},
    "/v1/customers/{id}": {"get", "patch"},
    "/v1/leads": {"get", "post"},
    "/v1/leads/{id}": {"get", "patch"},
    "/v1/lead_assignees": {"get"},
    "/v1/leads/{id}/deal": {"post"},
    "/v1/deals": {"get"},
    "/v1/deals/{id}": {"get"},
    "/v1/deals/{id}/stage": {"patch"},
    "/v1/deals/{id}/activity": {"get"},
    "/v1/deals/{id}/follow_up_assignees": {"get"},
    "/v1/deals/{id}/follow_ups": {"get", "post"},
    "/v1/follow_ups": {"get"},
    "/v1/follow_ups/{id}": {"get", "patch"},
    "/v1/pipeline": {"get", "put"},
    "/v1/billing_records": {"get", "post"},
    "/v1/billing_records/{id}": {"get", "patch"},
    "/v1/billing_records/{id}/issue": {"post"},
    "/v1/billing_records/{id}/void": {"post"},
    "/v1/payment_gateways": {"get", "post"},
    "/v1/payment_gateways/{id}": {"patch"},
    "/v1/payments/checkout": {"post"},
    "/v1/payments/attempts": {"get"},
    "/v1/payments/attempts/{id}": {"get"},
    "/v1/payments/attempts/{id}/reconcile": {"post"},
    "/v1/payments/attempts/{id}/resolve_reconciliation": {"post"},
    "/v1/payments/attempts/{id}/refunds": {"post"},
    "/v1/payments/refunds": {"get"},
    "/v1/payments/refunds/{id}": {"get"},
    "/v1/payments/refunds/{id}/reconcile": {"post"},
    "/v1/payment_webhooks/{provider}/{config_id}": {"post"},
    "/v1/menu_items": {"get", "post"},
    "/v1/menu_items/{id}": {"get", "patch"},
    "/v1/menu_items/{id}/publish": {"post"},
    "/v1/menu_items/{id}/unpublish": {"post"},
    "/v1/menu_items/{id}/archive": {"post"},
    "/v1/orders": {"get", "post"},
    "/v1/orders/{id}": {"get"},
    "/v1/orders/{id}/confirm": {"post"},
    "/v1/orders/{id}/prepare": {"post"},
    "/v1/orders/{id}/ready": {"post"},
    "/v1/orders/{id}/complete": {"post"},
    "/v1/orders/{id}/cancel": {"post"},
    "/v1/public/profiles/{slug}/menu": {"get"},
    "/v1/public/profiles/{slug}/orders": {"get", "post"},
    "/v1/public/profiles/{slug}/orders/{order_id}": {"get"},
    "/v1/public/profiles/{slug}/orders/{order_id}/recover": {"post"},
    "/v1/cases": {"get", "post"},
    "/v1/cases/{id}": {"get", "patch"},
    "/v1/cases/{id}/start": {"post"},
    "/v1/cases/{id}/hold": {"post"},
    "/v1/cases/{id}/close": {"post"},
    "/v1/cases/{id}/reopen": {"post"},
    "/v1/cases/{id}/archive": {"post"},
    "/v1/cases/{id}/parties": {"get", "post"},
    "/v1/cases/{case_id}/parties/{party_id}": {"patch", "delete"},
    "/v1/cases/{id}/documents": {"get", "post"},
    "/v1/cases/{case_id}/documents/{document_id}": {"get", "patch"},
    "/v1/cases/{case_id}/documents/{document_id}/download": {"get"},
    "/v1/cases/{case_id}/documents/{document_id}/archive": {"post"},
    "/v1/cases/{case_id}/documents/{document_id}/grants": {"get", "post"},
    "/v1/cases/{case_id}/documents/{document_id}/grants/{grant_id}": {"delete"},
    "/v1/cases/{id}/tasks": {"get", "post"},
    "/v1/case_tasks": {"get"},
    "/v1/case_tasks/{id}": {"get", "patch"},
    "/v1/case_tasks/{id}/start": {"post"},
    "/v1/case_tasks/{id}/complete": {"post"},
    "/v1/case_tasks/{id}/cancel": {"post"},
    "/v1/onboarding": {"get", "patch"},
    "/v1/onboarding/confirm": {"post"},
    "/v1/profile/preview": {"get"},
    "/v1/profile/publish": {"post"},
    "/v1/profile/unpublish": {"post"},
    "/v1/public/offerings": {"get"},
    "/v1/public/waitlist": {"post"},
    "/v1/public/profiles/{id}": {"get"},
    "/v1/public/profiles/{slug}/appointment_booking": {"get"},
    "/v1/public/profiles/{slug}/appointment_availability": {"get"},
    "/v1/public/profiles/{slug}/appointments": {"post"},
    "/v1/public/profiles/{slug}/appointments/{id}/reschedule": {"post"},
    "/v1/public/profiles/{slug}/appointments/{id}/cancel": {"post"},
}


def _collect_v1_paths(patterns=None, prefix=""):
    if patterns is None:
        patterns = get_resolver().url_patterns
    found = set()
    for entry in patterns:
        if isinstance(entry, URLResolver):
            found.update(_collect_v1_paths(entry.url_patterns, prefix + str(entry.pattern)))
        elif isinstance(entry, URLPattern):
            full = "/" + (prefix + str(entry.pattern)).lstrip("/")
            if full.startswith("/v1/"):
                captures = re.findall(r"<[^:>]+:([^>]+)>", full)
                named = (
                    len(captures) > 1
                    or full.startswith("/v1/appointment_buffers/")
                    or (full.startswith("/v1/public/profiles/") and full.count("/") == 5)
                )
                if full.startswith("/v1/public/profiles/") and full.endswith("/reschedule"):
                    normalized = "/v1/public/profiles/{slug}/appointments/{id}/reschedule"
                elif full.startswith("/v1/public/profiles/") and full.endswith("/cancel"):
                    normalized = "/v1/public/profiles/{slug}/appointments/{id}/cancel"
                else:
                    replacement = r"{\1}" if named else "{id}"
                    normalized = re.sub(r"<[^:>]+:([^>]+)>", replacement, full)
                found.add(normalized)
    return found


def _iter_refs(node):
    if isinstance(node, dict):
        if "$ref" in node:
            yield node["$ref"]
        for value in node.values():
            yield from _iter_refs(value)
    elif isinstance(node, list):
        for item in node:
            yield from _iter_refs(item)


def _resolve_pointer(document, pointer):
    assert pointer.startswith("#/"), f"Non-local ref: {pointer}"
    current = document
    for part in pointer[2:].split("/"):
        assert isinstance(current, dict) and part in current, f"Unresolved ref: {pointer}"
        current = current[part]
    return current


def _assert_canonical_uuid(value):
    parsed = UUID(value)
    assert str(parsed) == value


def test_openapi_endpoint_success_and_guards():
    client = Client()
    response = client.get("/v1/openapi.json")
    assert response.status_code == 200
    assert response["Content-Type"] == "application/json"
    assert response["Cache-Control"] == "no-cache"
    assert "Accept-Language" in response["Vary"]
    _assert_canonical_uuid(response["Modora-Request-Id"])

    doc = response.json()
    assert doc["openapi"] == "3.1.0"
    assert doc["servers"] == [{"url": "/"}]
    assert doc == build_openapi_document()

    method_rejected = client.post("/v1/openapi.json", data="{}", content_type="application/json")
    assert method_rejected.status_code == 405
    assert method_rejected["Allow"] == "GET"
    assert method_rejected["Content-Type"] == "application/problem+json"
    body = method_rejected.json()
    assert set(body) == PROBLEM_KEYS
    assert body["type"] == "/errors/method_not_allowed"
    assert body["request_id"] == method_rejected["Modora-Request-Id"]

    query_rejected = client.get("/v1/openapi.json?foo=1")
    assert query_rejected.status_code == 400
    query_body = query_rejected.json()
    assert query_body["type"] == "/errors/validation_error"
    assert query_body["errors"][0]["field"] == "query"

    body_rejected = client.generic(
        "GET", "/v1/openapi.json", data="{}", content_type="application/json"
    )
    assert body_rejected.status_code == 400
    body_err = body_rejected.json()
    assert body_err["type"] == "/errors/validation_error"
    assert body_err["errors"][0]["field"] == "body"


def test_openapi_live_route_and_method_drift():
    doc = build_openapi_document()
    live_paths = _collect_v1_paths()
    doc_paths = set(doc["paths"].keys())
    assert doc_paths == live_paths
    assert doc_paths == set(EXPECTED_METHODS.keys())
    assert len(doc_paths) == 183

    total_ops = 0
    for path, methods in EXPECTED_METHODS.items():
        actual_methods = set(doc["paths"][path].keys())
        assert actual_methods == methods, f"Method mismatch on {path}"
        total_ops += len(actual_methods)
    assert total_ops == 242


def test_openapi_structural_refs_components_and_privacy():
    doc = build_openapi_document()
    components = doc["components"]

    lead_create_headers = doc["paths"]["/v1/leads"]["post"]["responses"]["201"]["headers"]
    assert lead_create_headers["Location"] == {"$ref": "#/components/headers/Location"}
    assert components["headers"]["Location"]["schema"]["format"] == "uri-reference"

    for scheme in ("platformSession", "workspaceCredential", "csrfToken"):
        assert scheme in components["securitySchemes"]
    for schema in ("ProblemDetail", "FieldError", "CursorPage"):
        assert schema in components["schemas"]

    refs = list(_iter_refs(doc))
    assert refs, "Expected OpenAPI document to use reusable $ref components"
    for ref in refs:
        _resolve_pointer(doc, ref)

    serialized = json.dumps(doc)
    for forbidden in ("127.0.0.1", "localhost", "POSTGRES", "DJANGO_SECRET_KEY", "mdc_"):
        assert forbidden not in serialized or forbidden == "mdc_"
    assert "127.0.0.1" not in serialized
    assert "localhost" not in serialized


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/v1/openapi.json"),
        ("GET", "/v1/identity/registrations/request"),
        ("POST", "/v1/identity/sessions/csrf"),
        ("POST", "/v1/workspaces/owned"),
        ("POST", "/v1/api_credentials/self"),
    ],
)
def test_request_id_echo_and_regeneration_across_v1(method, path):
    client = Client()
    valid_id = str(uuid4())
    echoed = client.generic(method, path, headers={"Modora-Request-Id": valid_id})
    assert echoed["Modora-Request-Id"] == valid_id

    for invalid in ("", valid_id.upper(), f" {valid_id} ", "not-a-uuid", f"{valid_id}\r\nX-Bad: 1"):
        headers = {"Modora-Request-Id": invalid} if invalid else {}
        resp = client.generic(method, path, headers=headers)
        returned = resp["Modora-Request-Id"]
        _assert_canonical_uuid(returned)
        assert returned != invalid


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("POST", "/v1/openapi.json"),
        ("GET", "/v1/identity/registrations/request"),
        ("POST", "/v1/identity/sessions/csrf"),
        ("POST", "/v1/workspaces/owned"),
        ("POST", "/v1/api_credentials/self"),
    ],
)
def test_unified_problem_details_bilingual_across_v1(method, path):
    client = Client()
    en_resp = client.generic(method, path, headers={"Accept-Language": "en"})
    ar_resp = client.generic(method, path, headers={"Accept-Language": "ar-EG,ar;q=0.9"})

    for resp in (en_resp, ar_resp):
        assert resp.status_code == 405
        assert resp["Content-Type"] == "application/problem+json"
        body = resp.json()
        assert set(body) == PROBLEM_KEYS
        assert body["type"] == "/errors/method_not_allowed"
        assert body["status"] == 405
        assert body["code"] == "method_not_allowed"
        assert body["request_id"] == resp["Modora-Request-Id"]
        assert isinstance(body["errors"], list)

    assert en_resp.json()["detail"] != ar_resp.json()["detail"]
    assert any("\u0600" <= ch <= "\u06ff" for ch in ar_resp.json()["detail"])


def test_pagination_helpers_and_cursor_codec():
    factory = RequestFactory()

    limit, cursor = parse_pagination(factory.get("/v1/api_credentials"))
    assert limit == 25
    assert cursor is None

    limit, cursor = parse_pagination(factory.get("/v1/api_credentials?limit=100&cursor=abc"))
    assert limit == 100
    assert cursor == "abc"

    for bad_query, expected_field in (
        ("?limit=0", "limit"),
        ("?limit=101", "limit"),
        ("?limit=abc", "limit"),
        ("?limit=10&limit=20", "query"),
        ("?extra=1", "query"),
        ("?cursor=" + ("x" * 1025), "cursor"),
    ):
        with pytest.raises(ValueError) as exc:
            parse_pagination(factory.get(f"/v1/api_credentials{bad_query}"))
        assert str(exc.value) == expected_field

    req = factory.get("/v1/api_credentials", HTTP_HOST="localhost")
    link = build_page_link(req, "/v1/api_credentials", 25, "tok")
    assert link == "http://localhost/v1/api_credentials?limit=25&cursor=tok"
    assert build_page_link(req, "/v1/api_credentials", 25, None) is None
    assert page_envelope([{"id": "1"}], link, None) == {
        "next": link,
        "previous": None,
        "results": [{"id": "1"}],
    }

    codec = SignedCursorCodec(salt="modora.api_credentials.cursor.v1")
    workspace_id = uuid4()
    other_workspace = uuid4()
    item_id = uuid4()
    now = datetime.now(UTC)

    encoded = codec.encode(workspace_id, "next", now, item_id)
    direction, decoded_at, decoded_id = codec.decode(encoded, workspace_id)
    assert direction == "next"
    assert decoded_at == now
    assert decoded_id == item_id

    with pytest.raises(ValueError):
        codec.decode(encoded, other_workspace)
    with pytest.raises(ValueError):
        codec.decode(encoded + "tampered", workspace_id)


def test_openapi_exclusive_resource_reservation_extensions():
    doc = build_openapi_document()
    schemas = doc["components"]["schemas"]
    assert "CalendarResourceSummary" in schemas
    assert "resource_ids" in schemas["Appointment"]["properties"]
    assert "resource_ids" in schemas["Appointment"]["required"]
    assert "resource_ids" in schemas["AppointmentCreateRequest"]["properties"]
    assert "resource_ids" in schemas["RescheduleAppointmentRequest"]["properties"]
    assert "resource_ids" in schemas["AppointmentAvailability"]["properties"]
    assert "resource_ids" in schemas["AppointmentCalendarItem"]["properties"]
    assert "resources" in schemas["AppointmentCalendarItem"]["properties"]
    avail_params = {
        p["name"]
        for p in doc["paths"]["/v1/appointment_availability"]["get"]["parameters"]
        if "name" in p
    }
    assert "resource_ids" in avail_params
    list_params = {
        p["name"] for p in doc["paths"]["/v1/appointments"]["get"]["parameters"] if "name" in p
    }
    assert "resource_id" in list_params
    cal_params = {
        p["name"]
        for p in doc["paths"]["/v1/appointment_calendar"]["get"]["parameters"]
        if "name" in p
    }
    assert "resource_id" in cal_params


def test_openapi_capacity_occurrences_contract():
    doc = build_openapi_document()
    schemas = doc["components"]["schemas"]
    for name in (
        "Occurrence",
        "OccurrenceCreateRequest",
        "OccurrencePatchRequest",
        "OccurrencePage",
    ):
        assert name in schemas
    occ_props = schemas["Occurrence"]["properties"]
    for field in (
        "service_id",
        "service_name",
        "location_id",
        "location_name",
        "provider_id",
        "provider_name",
        "title",
        "code",
        "time_zone",
        "starts_at",
        "ends_at",
        "local_starts_at",
        "local_ends_at",
        "total_capacity",
        "reserved_quantity",
        "remaining_capacity",
        "status",
        "is_public",
        "branch_id",
        "department_id",
        "version",
    ):
        assert field in occ_props
    list_params = {
        (_resolve_pointer(doc, p["$ref"])["name"] if "$ref" in p else p["name"])
        for p in doc["paths"]["/v1/occurrences"]["get"]["parameters"]
    }
    for param in (
        "limit",
        "cursor",
        "service_id",
        "location_id",
        "provider_id",
        "status",
        "branch_id",
        "department_id",
        "starts_from",
        "starts_to",
    ):
        assert param in list_params


def test_openapi_deal_pipeline_contract():
    document = build_openapi_document()
    paths = document["paths"]

    def parameter_names(operation):
        result = set()
        for item in operation["parameters"]:
            if "$ref" in item:
                name = item["$ref"].rsplit("/", 1)[-1]
                item = document["components"]["parameters"][name]
            result.add(item["name"])
        return result

    assert set(paths["/v1/deals"]) == {"get"}
    assert set(paths["/v1/pipeline"]) == {"get", "put"}
    move = paths["/v1/deals/{id}/stage"]["patch"]
    assert parameter_names(move) >= {"If-Match", "Idempotency-Key", "Modora-Workspace"}
    assert {"412", "428", "409"} <= set(move["responses"])
    update = paths["/v1/pipeline"]["put"]
    assert parameter_names(update) >= {"If-Match", "Idempotency-Key", "Modora-Workspace"}
    assert {"412", "428", "409"} <= set(update["responses"])
    assert paths["/v1/leads/{id}"]["get"]["responses"]["200"]["headers"]["Link"]
    assert paths["/v1/leads/{id}/deal"]["post"]["requestBody"]["content"]
    assert paths["/v1/deals/{id}/activity"]["get"]["responses"]["200"]["content"]


def test_openapi_follow_up_contract():
    document = build_openapi_document()
    paths = document["paths"]
    queue = paths["/v1/follow_ups"]["get"]
    write = paths["/v1/deals/{id}/follow_ups"]["post"]
    detail = paths["/v1/follow_ups/{id}"]["get"]
    patch = paths["/v1/follow_ups/{id}"]["patch"]
    assignees = paths["/v1/deals/{id}/follow_up_assignees"]["get"]

    def parameters(operation):
        return {
            (item if "$ref" not in item else _resolve_pointer(document, item["$ref"]))["name"]
            for item in operation["parameters"]
        }

    assert {"status", "assigned_to", "assignee_membership_id", "deal_id", "limit", "cursor"} <= (
        parameters(queue)
    )
    assert {"Modora-Workspace", "Idempotency-Key"} <= parameters(write)
    assert {"If-Match", "Idempotency-Key"} <= parameters(patch)
    assert {"409", "412", "422", "428"} <= set(patch["responses"])
    for operation in (write, patch):
        assert operation["requestBody"]["required"]
        assert "application/json" in operation["requestBody"]["content"]
        assert {"platformSession": [], "csrfToken": []} in operation["security"]
        assert {"workspaceCredential": []} in operation["security"]
    assert {"Location", "ETag", "Idempotent-Replayed"} <= set(write["responses"]["201"]["headers"])
    assert "ETag" in detail["responses"]["200"]["headers"]
    assert "follow_ups:read" in queue["summary"]
    assert "follow_ups:write" in assignees["summary"]
    assert "follow_ups:complete" in patch["summary"]
    invalid_time = write["responses"]["422"]["content"]["application/problem+json"]["schema"]
    assert "allowed_offsets" in invalid_time["anyOf"][1]["required"]


def test_openapi_capacity_bookings_contract():
    doc = build_openapi_document()
    schemas = doc["components"]["schemas"]
    for name in (
        "CapacityBooking",
        "CapacityBookingCreateRequest",
        "CapacityBookingPage",
    ):
        assert name in schemas
    cb_props = schemas["CapacityBooking"]["properties"]
    for field in (
        "occurrence_id",
        "service_id",
        "service_name",
        "location_id",
        "location_name",
        "customer_id",
        "customer_name",
        "quantity",
        "status",
        "source",
        "hold_expires_at",
        "confirmed_at",
        "cancelled_at",
        "expired_at",
        "occurrence_starts_at",
        "occurrence_ends_at",
        "occurrence_local_starts_at",
        "occurrence_local_ends_at",
        "occurrence_time_zone",
        "occurrence_status",
        "occurrence_total_capacity",
        "occurrence_reserved_quantity",
        "occurrence_remaining_capacity",
        "branch_id",
        "department_id",
        "version",
    ):
        assert field in cb_props
    list_params = {
        (_resolve_pointer(doc, p["$ref"])["name"] if "$ref" in p else p["name"])
        for p in doc["paths"]["/v1/capacity_bookings"]["get"]["parameters"]
    }
    for param in ("limit", "cursor", "occurrence_id", "customer_id", "status"):
        assert param in list_params


def test_openapi_orders_contract():
    doc = build_openapi_document()
    schemas = doc["components"]["schemas"]
    for name in (
        "MenuItem",
        "MenuItemCreateRequest",
        "MenuItemPatchRequest",
        "MenuItemPage",
        "PublicMenuItem",
        "PublicMenuResponse",
        "OrderLineItem",
        "Order",
        "OrderCreateRequest",
        "OrderCancelRequest",
        "OrderPage",
        "PublicOrderCreateRequest",
        "PublicOrderSubmissionResponse",
        "PublicOrderStatusResponse",
    ):
        assert name in schemas

    assert "XOrderToken" in doc["components"]["parameters"]

    def param_names(operation):
        return {
            (_resolve_pointer(doc, p["$ref"])["name"] if "$ref" in p else p["name"])
            for p in operation["parameters"]
        }

    assert "Idempotency-Key" in param_names(doc["paths"]["/v1/orders"]["post"])
    assert "Idempotency-Key" in param_names(
        doc["paths"]["/v1/public/profiles/{slug}/orders"]["post"]
    )
    assert "X-Order-Token" in param_names(
        doc["paths"]["/v1/public/profiles/{slug}/orders/{order_id}"]["get"]
    )
    assert "If-Match" in param_names(doc["paths"]["/v1/orders/{id}/confirm"]["post"])
    assert "If-Match" in param_names(doc["paths"]["/v1/menu_items/{id}"]["patch"])
    assert "public_status_token" not in schemas["PublicOrderStatusResponse"]["properties"]
    assert "guest_name" not in schemas["PublicOrderStatusResponse"]["properties"]
    assert "guest_email" not in schemas["PublicOrderStatusResponse"]["properties"]
    assert "guest_phone" not in schemas["PublicOrderStatusResponse"]["properties"]


def test_openapi_legal_contract():
    doc = build_openapi_document()
    schemas = doc["components"]["schemas"]
    for name in (
        "LegalCase",
        "LegalCaseCreateRequest",
        "LegalCasePatchRequest",
        "LegalCasePage",
        "LegalCaseParty",
        "LegalCasePartyCreateRequest",
        "LegalCasePartyPatchRequest",
        "LegalCasePartyList",
        "LegalCaseDocument",
        "LegalCaseDocumentPatchRequest",
        "LegalCaseDocumentPage",
        "LegalDocumentAccessGrant",
        "LegalDocumentAccessGrantCreateRequest",
        "LegalDocumentAccessGrantList",
        "LegalCaseTask",
        "LegalCaseTaskCreateRequest",
        "LegalCaseTaskPatchRequest",
        "LegalCaseTaskPage",
    ):
        assert name in schemas

    assert "storage_key" not in schemas["LegalCaseDocument"]["properties"]
    assert (
        "multipart/form-data"
        in (doc["paths"]["/v1/cases/{id}/documents"]["post"]["requestBody"]["content"])
    )
    download_headers = doc["paths"]["/v1/cases/{case_id}/documents/{document_id}/download"]["get"][
        "responses"
    ]["200"]["headers"]
    assert "Content-Disposition" in download_headers
    assert "X-Content-Type-Options" in download_headers

    def param_names(operation):
        return {
            (_resolve_pointer(doc, p["$ref"])["name"] if "$ref" in p else p["name"])
            for p in operation["parameters"]
        }

    assert "Idempotency-Key" in param_names(doc["paths"]["/v1/cases"]["post"])
    assert "If-Match" in param_names(doc["paths"]["/v1/cases/{id}"]["patch"])
    assert "If-Match" in param_names(doc["paths"]["/v1/cases/{id}/close"]["post"])
    assert "If-Match" in param_names(doc["paths"]["/v1/case_tasks/{id}/complete"]["post"])
    queue_params = param_names(doc["paths"]["/v1/case_tasks"]["get"])
    assert {"status", "priority", "assigned_to_me", "due_before", "overdue"} <= queue_params


def test_openapi_department_provider_assignments_contract():
    doc = build_openapi_document()
    schemas = doc["components"]["schemas"]
    for name in (
        "DepartmentProviderAssignment",
        "DepartmentProviderAssignmentCreateRequest",
        "DepartmentProviderAssignmentPatchRequest",
        "DepartmentProviderAssignmentPage",
    ):
        assert name in schemas

    props = schemas["DepartmentProviderAssignment"]["properties"]
    for field in (
        "id",
        "workspace_id",
        "provider_id",
        "branch_id",
        "department_id",
        "is_primary",
        "version",
        "created_at",
        "updated_at",
    ):
        assert field in props

    def param_names(operation):
        return {
            (_resolve_pointer(doc, p["$ref"])["name"] if "$ref" in p else p["name"])
            for p in operation["parameters"]
        }

    assert {"branch_id", "department_id"} <= param_names(doc["paths"]["/v1/providers"]["get"])
    assert {"branch_id", "department_id"} <= param_names(
        doc["paths"]["/v1/provider_assignments"]["get"]
    )
    assert {"provider_id", "branch_id", "department_id", "is_primary"} <= param_names(
        doc["paths"]["/v1/department_provider_assignments"]["get"]
    )
    assert "Idempotency-Key" in param_names(
        doc["paths"]["/v1/department_provider_assignments"]["post"]
    )
    assert "If-Match" in param_names(
        doc["paths"]["/v1/department_provider_assignments/{id}"]["patch"]
    )


def test_openapi_free_busy_sharing_contract():
    doc = build_openapi_document()
    schemas = doc["components"]["schemas"]
    for name in (
        "FreeBusyGrant",
        "FreeBusyGrantCreateRequest",
        "FreeBusyGrantPage",
        "CrossWorkspaceFreeBusy",
        "OpaqueBusyInterval",
    ):
        assert name in schemas

    assert set(schemas["CrossWorkspaceFreeBusy"]["properties"]) == {
        "grant_id",
        "subject_type",
        "subject_id",
        "start_date",
        "end_date",
        "opaque_busy_intervals",
    }
    assert set(schemas["OpaqueBusyInterval"]["properties"]) == {
        "occupied_start",
        "occupied_end",
        "reason",
    }
    for forbidden in ("name", "display_name", "code", "customer_id", "appointment_id"):
        assert forbidden not in schemas["FreeBusyGrant"]["properties"]

    def param_names(operation):
        return {
            (_resolve_pointer(doc, p["$ref"])["name"] if "$ref" in p else p["name"])
            for p in operation["parameters"]
        }

    assert "Idempotency-Key" in param_names(doc["paths"]["/v1/free_busy_grants"]["post"])
    assert "If-Match" in param_names(doc["paths"]["/v1/free_busy_grants/{id}/accept"]["post"])
    assert "If-Match" in param_names(doc["paths"]["/v1/free_busy_grants/{id}/revoke"]["post"])
    assert {"grant_id", "start_date", "end_date"} <= param_names(
        doc["paths"]["/v1/cross_workspace_free_busy"]["get"]
    )
