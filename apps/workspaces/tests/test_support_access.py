"""Tests for P5.03 domain redaction, RBAC, isolation, pagination, and audited inspection."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

from django.test import RequestFactory, SimpleTestCase, TestCase

from apps.identity.application.ports import AuthenticationRequired
from apps.workspaces.api.support_access_views import (
    workspace_audit_entries_endpoint,
    workspace_support_inspect_endpoint,
)
from apps.workspaces.application.support_access import (
    SupportAccessDenied,
    SupportAccessService,
    SupportAccessValidation,
)
from apps.workspaces.domain.support_access import (
    DEFAULT_PAGE_LIMIT,
    MAX_PAGE_LIMIT,
    REDACTED,
    SUPPORT_ACCESS_INSPECTED,
    build_support_summary,
    decode_audit_cursor,
    encode_audit_cursor,
    normalize_page_limit,
    redact_audit_entry,
    redact_mapping,
    redact_text,
    validate_audit_action,
    validate_inspection_reason,
    validate_inspection_scope,
)


class SupportAccessDomainTests(SimpleTestCase):
    def test_redact_text_masks_tokens_hashes_emails_and_phones(self):
        fake_jwt = ".".join(["eyJhbGciOiJIUzI1NiJ9", "eyJzdWIiOiIxMjM0NTY3OCJ9", "abcdefghijklmno"])
        raw = (
            "Contact owner@example.test or +20 100 555 0199 "
            "Bearer sk_live_abc123 hash="
            "0123456789abcdef0123456789abcdef0123456789abcdef "
            f"jwt={fake_jwt}"
        )
        cleaned = redact_text(raw)
        self.assertNotIn("owner@example.test", cleaned)
        self.assertNotIn("100 555 0199", cleaned)
        self.assertNotIn("sk_live_abc123", cleaned)
        self.assertNotIn("0123456789abcdef0123456789abcdef", cleaned)
        self.assertNotIn("eyJhbGciOiJIUzI1NiJ9", cleaned)
        self.assertIn(REDACTED, cleaned)

    def test_redact_mapping_masks_sensitive_keys_recursively(self):
        data = {
            "time_zone": "Africa/Cairo",
            "password_hash": "argon2$secret",
            "api_key": "mod_secret_value",
            "nested": {
                "owner_email": "alice@example.test",
                "phone_number": "+1 415 555 0100",
                "csrf_token": "tok_123",
                "safe_note": "Updated locale",
            },
        }
        redacted = redact_mapping(data)
        self.assertEqual(redacted["time_zone"], "Africa/Cairo")
        self.assertEqual(redacted["password_hash"], REDACTED)
        self.assertEqual(redacted["api_key"], REDACTED)
        self.assertEqual(redacted["nested"]["owner_email"], REDACTED)
        self.assertEqual(redacted["nested"]["phone_number"], REDACTED)
        self.assertEqual(redacted["nested"]["csrf_token"], REDACTED)
        self.assertEqual(redacted["nested"]["safe_note"], "Updated locale")

    def test_redact_audit_entry_returns_safe_payload(self):
        entry_id = uuid4()
        membership_id = uuid4()
        request_id = uuid4()
        now = datetime(2026, 12, 25, 10, 0, tzinfo=UTC)
        payload = redact_audit_entry(
            entry_id=entry_id,
            action="workspace.settings_updated",
            actor_membership_id=membership_id,
            occurred_at=now,
            request_id=request_id,
            changed_fields={"currency": "EGP", "session_token": "secret"},
        )
        self.assertEqual(payload["id"], str(entry_id))
        self.assertEqual(payload["changed_fields"]["currency"], "EGP")
        self.assertEqual(payload["changed_fields"]["session_token"], REDACTED)

    def test_validate_inspection_reason(self):
        self.assertEqual(
            validate_inspection_reason("  Investigating   billing mismatch  "),
            "Investigating billing mismatch",
        )
        for bad in ("", "   ", "short", "a" * 501, "valid\nreason", None, 123):
            with self.assertRaises(ValueError):
                validate_inspection_reason(bad)

    def test_validate_scope_and_action(self):
        self.assertEqual(validate_inspection_scope("workspace_settings"), "workspace_settings")
        with self.assertRaises(ValueError):
            validate_inspection_scope("raw_secrets")

        self.assertIsNone(validate_audit_action(None))
        self.assertEqual(validate_audit_action(SUPPORT_ACCESS_INSPECTED), SUPPORT_ACCESS_INSPECTED)
        with self.assertRaises(ValueError):
            validate_audit_action("workspace.deleted")

    def test_pagination_limits_and_cursor_round_trip(self):
        self.assertEqual(normalize_page_limit(None), DEFAULT_PAGE_LIMIT)
        self.assertEqual(normalize_page_limit("10"), 10)
        self.assertEqual(normalize_page_limit(MAX_PAGE_LIMIT), MAX_PAGE_LIMIT)
        for bad in (0, -1, 101, "abc", True, False):
            with self.assertRaises(ValueError):
                normalize_page_limit(bad)

        now = datetime(2026, 12, 25, 12, 30, 15, tzinfo=UTC)
        entry_id = uuid4()
        cursor = encode_audit_cursor(now, entry_id)
        decoded_ts, decoded_id = decode_audit_cursor(cursor)
        self.assertEqual(decoded_ts, now)
        self.assertEqual(decoded_id, entry_id)
        with self.assertRaises(ValueError):
            decode_audit_cursor("not-a-valid-cursor")

    def test_build_support_summary_drops_non_allowlisted_pii(self):
        ws_id = "6be83ce0-7b9d-4250-9793-a530243b287b"
        summary = build_support_summary(
            "workspace_settings",
            {
                "workspace_id": ws_id,
                "default_locale": "en",
                "currency": "EGP",
                "time_zone": "Africa/Cairo",
                "owner_email": "owner@example.test",
                "api_secret": "do-not-leak",
            },
        )
        self.assertEqual(summary["workspace_id"], ws_id)
        self.assertNotIn("owner_email", summary)
        self.assertNotIn("api_secret", summary)
        self.assertEqual(
            build_support_summary("workspace_settings", {"workspace_id": "owner@example.test"}),
            {"workspace_id": REDACTED},
        )


class SupportAccessServiceTests(TestCase):
    def setUp(self):
        self.account_id = uuid4()
        self.workspace_id = uuid4()
        self.membership_id = uuid4()
        self.service = SupportAccessService(lambda _token: self.account_id)

    @patch("apps.workspaces.application.support_access.owner_membership_for", return_value=None)
    def test_list_audit_entries_denies_non_owner_or_cross_tenant(self, _mock_owner):
        with self.assertRaises(SupportAccessDenied):
            self.service.list_audit_entries("valid-session", self.workspace_id)

    def test_list_audit_entries_rejects_invalid_pagination_and_action(self):
        with self.assertRaises(SupportAccessValidation) as ctx:
            self.service.list_audit_entries(
                "valid-session",
                self.workspace_id,
                action="invalid.action",
                limit=101,
                cursor="bad",
            )
        fields = {field for field, _ in ctx.exception.errors}
        self.assertEqual(fields, {"action", "limit", "cursor"})

    @patch("apps.workspaces.application.support_access.WorkspaceAuditEntry")
    @patch("apps.workspaces.application.support_access.owner_membership_for")
    def test_list_audit_entries_paginates_and_redacts(self, mock_owner, mock_model):
        mock_owner.return_value = self.membership_id
        now = datetime(2026, 12, 25, 10, 0, tzinfo=UTC)
        row_1 = SimpleNamespace(
            id=uuid4(),
            action="workspace.settings_updated",
            actor_membership_id=self.membership_id,
            occurred_at=now,
            request_id=uuid4(),
            changed_fields={"time_zone": "Africa/Cairo", "email": "owner@example.test"},
        )
        row_2 = SimpleNamespace(
            id=uuid4(),
            action="workspace.created",
            actor_membership_id=self.membership_id,
            occurred_at=now,
            request_id=None,
            changed_fields=[],
        )
        qs = MagicMock()
        qs.only.return_value = qs
        qs.filter.return_value = qs
        qs.order_by.return_value = [row_1, row_2]
        mock_model.objects.filter.return_value = qs

        page = self.service.list_audit_entries("valid-session", self.workspace_id, limit=1)
        self.assertTrue(page["has_more"])
        self.assertIsNotNone(page["next_cursor"])
        self.assertEqual(len(page["results"]), 1)
        self.assertEqual(page["results"][0]["changed_fields"]["email"], REDACTED)

    @patch("apps.workspaces.application.support_access.owner_membership_for", return_value=None)
    def test_inspect_workspace_denies_unauthorized_caller(self, _mock_owner):
        with self.assertRaises(SupportAccessDenied):
            self.service.inspect_workspace(
                "valid-session",
                self.workspace_id,
                scope="workspace_settings",
                reason="Checking timezone configuration",
                request_id=str(uuid4()),
            )

    @patch("apps.workspaces.application.support_access.WorkspaceAuditEntry")
    @patch("apps.workspaces.application.support_access.Workspace")
    @patch("apps.workspaces.application.support_access.owner_membership_for")
    def test_inspect_workspace_records_transactional_audit_entry(
        self, mock_owner, mock_workspace, mock_audit
    ):
        mock_owner.return_value = self.membership_id
        updated_at = datetime(2026, 12, 25, 9, 0, tzinfo=UTC)
        mock_workspace.objects.filter.return_value.values.return_value.first.return_value = {
            "id": self.workspace_id,
            "default_locale": "en",
            "currency": "EGP",
            "time_zone": "Africa/Cairo",
            "updated_at": updated_at,
        }
        created_entry = SimpleNamespace(id=uuid4())
        mock_audit.objects.create.return_value = created_entry
        req_id = str(uuid4())

        result = self.service.inspect_workspace(
            "valid-session",
            self.workspace_id,
            scope="workspace_settings",
            reason="Verifying issue reported by owner@example.test",
            request_id=req_id,
        )

        self.assertEqual(result["audit_entry_id"], str(created_entry.id))
        self.assertEqual(result["scope"], "workspace_settings")
        self.assertEqual(result["summary"]["currency"], "EGP")
        mock_owner.assert_called_once()
        self.assertTrue(mock_owner.call_args.kwargs["lock"])
        mock_audit.objects.create.assert_called_once()
        create_kwargs = mock_audit.objects.create.call_args.kwargs
        self.assertEqual(create_kwargs["action"], SUPPORT_ACCESS_INSPECTED)
        self.assertEqual(create_kwargs["actor_membership_id"], self.membership_id)
        self.assertNotIn("owner@example.test", create_kwargs["changed_fields"]["reason_redacted"])


class SupportAccessApiTests(SimpleTestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.workspace_id = str(uuid4())

    def _base_headers(self):
        return {
            "HTTP_MODORA_WORKSPACE": self.workspace_id,
            "HTTP_ACCEPT_LANGUAGE": "en",
        }

    @patch("apps.workspaces.api.support_access_views.permitted", return_value=True)
    @patch("apps.workspaces.api.support_access_views.support_access_service")
    def test_get_audit_entries_unauthenticated_returns_401_no_store(
        self, mock_service, _mock_permitted
    ):
        mock_service.return_value.list_audit_entries.side_effect = AuthenticationRequired()
        request = self.factory.get("/v1/workspace_audit_entries", **self._base_headers())
        request.modora_request_id = str(uuid4())
        response = workspace_audit_entries_endpoint(request)
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response["Cache-Control"], "no-store")
        body = json.loads(response.content)
        self.assertEqual(body["code"], "authentication_required")

    @patch("apps.workspaces.api.support_access_views.permitted", return_value=True)
    def test_get_audit_entries_rejects_bearer_authorization(self, _mock_permitted):
        headers = {**self._base_headers(), "HTTP_AUTHORIZATION": "Bearer mod_token_123"}
        request = self.factory.get("/v1/workspace_audit_entries", **headers)
        request.modora_request_id = str(uuid4())
        response = workspace_audit_entries_endpoint(request)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response["Cache-Control"], "no-store")

    @patch("apps.workspaces.api.support_access_views.permitted", return_value=True)
    @patch("apps.workspaces.api.support_access_views.support_access_service")
    def test_get_audit_entries_cross_tenant_denied_403(self, mock_service, _mock_permitted):
        mock_service.return_value.list_audit_entries.side_effect = SupportAccessDenied()
        request = self.factory.get("/v1/workspace_audit_entries", **self._base_headers())
        request.modora_request_id = str(uuid4())
        response = workspace_audit_entries_endpoint(request)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response["Cache-Control"], "no-store")

    @patch("apps.workspaces.api.support_access_views.permitted", return_value=True)
    def test_get_audit_entries_rejects_unknown_query_param(self, _mock_permitted):
        request = self.factory.get(
            "/v1/workspace_audit_entries?unexpected=1", **self._base_headers()
        )
        request.modora_request_id = str(uuid4())
        response = workspace_audit_entries_endpoint(request)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response["Cache-Control"], "no-store")

    @patch("apps.workspaces.api.support_access_views.permitted", return_value=True)
    @patch("apps.workspaces.api.support_access_views.support_access_service")
    def test_get_audit_entries_returns_200_no_store(self, mock_service, _mock_permitted):
        mock_service.return_value.list_audit_entries.return_value = {
            "results": [],
            "next_cursor": None,
            "has_more": False,
            "limit": 25,
        }
        request = self.factory.get("/v1/workspace_audit_entries", **self._base_headers())
        request.modora_request_id = str(uuid4())
        response = workspace_audit_entries_endpoint(request)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Cache-Control"], "no-store")
        self.assertEqual(json.loads(response.content)["results"], [])

    @patch("apps.workspaces.api.support_access_views.CsrfViewMiddleware")
    @patch("apps.workspaces.api.support_access_views.permitted", return_value=True)
    @patch("apps.workspaces.api.support_access_views.support_access_service")
    def test_post_inspect_requires_reason_and_returns_summary(
        self, mock_service, _mock_permitted, mock_csrf
    ):
        mock_csrf.return_value.process_view.return_value = None
        mock_service.return_value.inspect_workspace.return_value = {
            "audit_entry_id": str(uuid4()),
            "workspace_id": self.workspace_id,
            "scope": "workspace_settings",
            "inspected_at": "2026-12-25T10:00:00+00:00",
            "summary": {"workspace_id": self.workspace_id, "currency": "EGP"},
        }
        request = self.factory.post(
            "/v1/workspace_support_access/inspect",
            data=json.dumps(
                {
                    "scope": "workspace_settings",
                    "reason": "Investigating reported timezone display issue",
                }
            ),
            content_type="application/json",
            **self._base_headers(),
        )
        request.modora_request_id = str(uuid4())
        response = workspace_support_inspect_endpoint(request)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Cache-Control"], "no-store")
        self.assertEqual(json.loads(response.content)["scope"], "workspace_settings")

    @patch("apps.workspaces.api.support_access_views.CsrfViewMiddleware")
    @patch("apps.workspaces.api.support_access_views.permitted", return_value=True)
    def test_post_inspect_missing_reason_returns_400(self, _mock_permitted, mock_csrf):
        mock_csrf.return_value.process_view.return_value = None
        request = self.factory.post(
            "/v1/workspace_support_access/inspect",
            data=json.dumps({"scope": "workspace_settings"}),
            content_type="application/json",
            **self._base_headers(),
        )
        request.modora_request_id = str(uuid4())
        response = workspace_support_inspect_endpoint(request)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response["Cache-Control"], "no-store")
