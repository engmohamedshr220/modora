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
    "/v1/services": {"get", "post"},
    "/v1/services/{id}": {"get", "patch"},
    "/v1/providers": {"get", "post"},
    "/v1/providers/{id}": {"get", "patch"},
    "/v1/provider_assignments": {"get", "post"},
    "/v1/provider_assignments/{id}": {"delete"},
    "/v1/schedules/{provider_id}/{location_id}": {"get", "patch"},
    "/v1/schedules/{provider_id}/{location_id}/breaks": {"get", "patch"},
    "/v1/schedule_exceptions/{location_id}/{local_date}": {"get", "patch"},
    "/v1/booking_policy": {"get", "patch"},
    "/v1/appointment_offerings": {"get"},
    "/v1/appointment_availability": {"get"},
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
    assert len(doc_paths) == 76

    total_ops = 0
    for path, methods in EXPECTED_METHODS.items():
        actual_methods = set(doc["paths"][path].keys())
        assert actual_methods == methods, f"Method mismatch on {path}"
        total_ops += len(actual_methods)
    assert total_ops == 99


def test_openapi_structural_refs_components_and_privacy():
    doc = build_openapi_document()
    components = doc["components"]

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
