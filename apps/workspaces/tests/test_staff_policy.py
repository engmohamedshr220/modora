"""Pure domain tests for P6.01 staff invitations, revocation rules, and RBAC matrix."""

from __future__ import annotations

import ast
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path

from apps.integrations.domain.credentials import (
    MEMBERSHIPS_READ,
    MEMBERSHIPS_WRITE,
    SCOPE_BITS,
    mask_scopes,
    scope_mask,
)
from apps.integrations.domain.webhooks import ALLOWED_EVENT_TYPES
from apps.workspaces.domain.audit import (
    MEMBERSHIP_ACCEPTED,
    MEMBERSHIP_INVITATION_REVOKED,
    MEMBERSHIP_INVITED,
    MEMBERSHIP_REVOKED,
)
from apps.workspaces.domain.permissions import (
    MANAGE_CREDENTIALS,
    MANAGE_WEBHOOKS,
    PUBLISH_PROFILE,
    READ_APPOINTMENTS,
    READ_BOOKING_POLICY,
    READ_CUSTOMERS,
    READ_LOCATIONS,
    READ_MEMBERSHIPS,
    READ_ONBOARDING,
    READ_PROFILE,
    READ_PROVIDERS,
    READ_SCHEDULES,
    READ_SERVICES,
    READ_SETTINGS,
    WRITE_APPOINTMENTS,
    WRITE_BOOKING_POLICY,
    WRITE_CUSTOMERS,
    WRITE_LOCATIONS,
    WRITE_MEMBERSHIPS,
    WRITE_ONBOARDING,
    WRITE_PROFILE,
    WRITE_PROVIDERS,
    WRITE_SCHEDULES,
    WRITE_SERVICES,
    WRITE_SETTINGS,
    roles_granting,
)
from apps.workspaces.domain.staff import (
    DELIVERY_BACKOFF_SECONDS,
    INVITABLE_ROLES,
    TOKEN_PATTERN,
    effective_invitation_status,
    ensure_invitation_acceptable,
    ensure_invitation_revocable,
    ensure_membership_revocable,
    next_delivery_retry_at,
    render_staff_invitation_email,
    validate_invitable_role,
    validate_invitation_locale,
    validate_invitation_status_filter,
    validate_invitation_token_syntax,
    validate_membership_status_filter,
)
from apps.workspaces.domain.support_access import ALLOWED_AUDIT_ACTIONS


class StaffDomainPolicyTests(unittest.TestCase):
    def test_domain_module_has_no_django_imports(self):
        source = Path("apps/workspaces/domain/staff.py").read_text()
        tree = ast.parse(source)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertFalse(alias.name.startswith("django"))
            elif isinstance(node, ast.ImportFrom) and node.module:
                self.assertFalse(node.module.startswith("django"))
                self.assertFalse(node.module.startswith("apps."))

    def test_invitable_role_validation(self):
        self.assertEqual(INVITABLE_ROLES, ("receptionist", "provider"))
        self.assertEqual(validate_invitable_role("receptionist"), "receptionist")
        self.assertEqual(validate_invitable_role("provider"), "provider")
        for bad in ("owner", "admin", "member", "", None, 123):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                validate_invitable_role(bad)

    def test_locale_and_status_filters(self):
        self.assertEqual(validate_invitation_locale(None, "ar"), "ar")
        self.assertEqual(validate_invitation_locale(None, "xx"), "en")
        self.assertEqual(validate_invitation_locale("en", "ar"), "en")
        self.assertEqual(validate_invitation_locale("ar", "en"), "ar")
        with self.assertRaises(ValueError):
            validate_invitation_locale("fr", "en")

        self.assertIsNone(validate_membership_status_filter(None))
        self.assertIsNone(validate_membership_status_filter(""))
        self.assertEqual(validate_membership_status_filter("active"), "active")
        self.assertEqual(validate_membership_status_filter("revoked"), "revoked")
        with self.assertRaises(ValueError):
            validate_membership_status_filter("pending")

        self.assertIsNone(validate_invitation_status_filter(None))
        for status in ("pending", "accepted", "revoked", "expired"):
            self.assertEqual(validate_invitation_status_filter(status), status)
        with self.assertRaises(ValueError):
            validate_invitation_status_filter("active")

    def test_token_syntax(self):
        valid = "msi_" + ("A" * 43)
        self.assertTrue(TOKEN_PATTERN.fullmatch(valid))
        self.assertEqual(validate_invitation_token_syntax(valid), valid)
        for bad in (
            None,
            "",
            "mdc_" + ("A" * 43),
            "msi_" + ("A" * 42),
            "msi_" + ("A" * 44),
            "msi_" + ("!" * 43),
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                validate_invitation_token_syntax(bad)

    def test_invitation_and_membership_transitions(self):
        now = datetime(2027, 1, 10, 12, 0, tzinfo=UTC)
        future = now + timedelta(days=1)
        past = now - timedelta(seconds=1)

        self.assertEqual(effective_invitation_status("pending", future, now), "pending")
        self.assertEqual(effective_invitation_status("pending", now, now), "expired")
        self.assertEqual(effective_invitation_status("pending", past, now), "expired")
        self.assertEqual(effective_invitation_status("accepted", past, now), "accepted")
        self.assertEqual(effective_invitation_status("revoked", future, now), "revoked")

        ensure_invitation_revocable("pending", future, now)
        ensure_invitation_acceptable("pending", future, now)
        for status, exp in (
            ("pending", now),
            ("accepted", future),
            ("revoked", future),
            ("expired", future),
        ):
            with self.assertRaises(ValueError):
                ensure_invitation_revocable(status, exp, now)
            with self.assertRaises(ValueError):
                ensure_invitation_acceptable(status, exp, now)

        ensure_membership_revocable("receptionist", "active", is_workspace_owner=False)
        ensure_membership_revocable("provider", "active", is_workspace_owner=False)
        for role, status, is_owner in (
            ("owner", "active", True),
            ("owner", "active", False),
            ("receptionist", "active", True),
            ("receptionist", "revoked", False),
            ("provider", "revoked", False),
        ):
            with self.assertRaises(ValueError):
                ensure_membership_revocable(role, status, is_workspace_owner=is_owner)

    def test_delivery_backoff_schedule(self):
        now = datetime(2027, 1, 10, 12, 0, tzinfo=UTC)
        self.assertEqual(DELIVERY_BACKOFF_SECONDS, (60, 300, 1800, 7200))
        self.assertEqual(next_delivery_retry_at(1, now), now + timedelta(seconds=60))
        self.assertEqual(next_delivery_retry_at(2, now), now + timedelta(seconds=300))
        self.assertEqual(next_delivery_retry_at(3, now), now + timedelta(seconds=1800))
        self.assertEqual(next_delivery_retry_at(4, now), now + timedelta(seconds=7200))
        self.assertIsNone(next_delivery_retry_at(5, now))
        self.assertIsNone(next_delivery_retry_at(0, now))

    def test_bilingual_invitation_email_render(self):
        token = "msi_" + ("B" * 43)
        url = f"https://app.modora.example/accept-invitation#token={token}"
        en_subject, en_body = render_staff_invitation_email(
            "en",
            workspace_name="Cairo Clinic",
            role="receptionist",
            accept_url=url,
            token=token,
            expires_at_utc="2027-01-17T12:00:00Z",
        )
        self.assertIn("Cairo Clinic", en_subject)
        self.assertIn("Receptionist", en_body)
        self.assertIn(url, en_body)
        self.assertIn(token, en_body)
        self.assertIn("2027-01-17T12:00:00Z", en_body)

        ar_subject, ar_body = render_staff_invitation_email(
            "ar",
            workspace_name="عيادة القاهرة",
            role="provider",
            accept_url=url,
            token=token,
            expires_at_utc="2027-01-17T12:00:00Z",
        )
        self.assertIn("عيادة القاهرة", ar_subject)
        self.assertIn("مقدم خدمة", ar_body)
        self.assertIn(url, ar_body)
        self.assertIn(token, ar_body)

    def test_rbac_audit_scope_and_event_registries(self):
        operational = frozenset({"owner", "receptionist", "provider"})
        owner_only = frozenset({"owner"})
        for perm in (
            READ_APPOINTMENTS,
            WRITE_APPOINTMENTS,
            READ_CUSTOMERS,
            READ_LOCATIONS,
            READ_SERVICES,
            READ_PROVIDERS,
            READ_SCHEDULES,
            READ_BOOKING_POLICY,
        ):
            self.assertEqual(roles_granting(perm), operational, perm)

        self.assertEqual(roles_granting(WRITE_CUSTOMERS), frozenset({"owner", "receptionist"}))

        for perm in (
            READ_SETTINGS,
            WRITE_SETTINGS,
            READ_PROFILE,
            WRITE_PROFILE,
            PUBLISH_PROFILE,
            WRITE_LOCATIONS,
            WRITE_SERVICES,
            WRITE_PROVIDERS,
            WRITE_SCHEDULES,
            WRITE_BOOKING_POLICY,
            READ_ONBOARDING,
            WRITE_ONBOARDING,
            MANAGE_CREDENTIALS,
            MANAGE_WEBHOOKS,
            READ_MEMBERSHIPS,
            WRITE_MEMBERSHIPS,
        ):
            self.assertEqual(roles_granting(perm), owner_only, perm)

        for action in (
            MEMBERSHIP_INVITED,
            MEMBERSHIP_INVITATION_REVOKED,
            MEMBERSHIP_ACCEPTED,
            MEMBERSHIP_REVOKED,
        ):
            self.assertIn(action, ALLOWED_AUDIT_ACTIONS)
            self.assertIn(action, ALLOWED_EVENT_TYPES)

        self.assertEqual(SCOPE_BITS[MEMBERSHIPS_READ], 1024)
        self.assertEqual(SCOPE_BITS[MEMBERSHIPS_WRITE], 2048)
        self.assertEqual(scope_mask([MEMBERSHIPS_READ, MEMBERSHIPS_WRITE]), 3072)
        self.assertEqual(mask_scopes(3072), (MEMBERSHIPS_READ, MEMBERSHIPS_WRITE))
