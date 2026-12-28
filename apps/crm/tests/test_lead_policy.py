import unittest
from uuid import uuid4

from apps.crm.domain.leads import format_etag, parse_etag, validate_create, validate_patch
from apps.workspaces.application.permissions import WORKSPACE_WIDE_SCOPE, ActorScope


class LeadPolicyTests(unittest.TestCase):
    def test_normalizes_unicode_and_preserves_contact_display_values(self):
        branch_id = uuid4()
        department_id = uuid4()
        scope = ActorScope(uuid4(), "receptionist", branch_id, department_id, False)
        lead = validate_create(
            {
                "full_name": "  Cafe\u0301  ",
                "phone": " +20 (100) 234-5678 ",
            },
            actor_scope=scope,
        )
        self.assertEqual(lead["full_name"], "Café")
        self.assertEqual(lead["phone"], "+20 (100) 234-5678")
        self.assertEqual(lead["branch_id"], branch_id)
        self.assertEqual(lead["department_id"], department_id)
        self.assertEqual(lead["source"], "manual")

    def test_explicit_scope_and_contact_invariants(self):
        branch_id = uuid4()
        scope = ActorScope(uuid4(), "receptionist", branch_id, None, False)
        self.assertEqual(
            validate_create(
                {"full_name": "Lead", "email": " sales@example.com ", "branch_id": str(branch_id)},
                actor_scope=scope,
            )["email"],
            "sales@example.com",
        )
        invalid_values = (
            {"full_name": "Lead"},
            {"full_name": "Lead", "email": "bad"},
            {"full_name": "Lead", "email": "x@example.com", "notes": "line\u202e"},
            {"full_name": "Lead", "phone": "+1234567", "department_id": str(uuid4())},
            {"full_name": "Lead", "email": "x@example.com", "other": "value"},
            {"full_name": "Lead", "email": "x@example.com", "branch_id": str(uuid4())},
        )
        for values in invalid_values:
            with self.subTest(values=values), self.assertRaises(ValueError):
                validate_create(values, actor_scope=scope)

    def test_rejects_unicode_whitespace_in_email_and_unicode_line_separators(self):
        for values in (
            {"full_name": "Lead", "email": "sales\u00a0team@example.com"},
            {"full_name": "Sales\u2028Team", "email": "sales@example.com"},
            {"full_name": "Lead", "email": "sales@example.com", "phone": "+20\u2029(100)1234567"},
        ):
            with self.subTest(values=values), self.assertRaises(ValueError):
                validate_create(values, actor_scope=WORKSPACE_WIDE_SCOPE)

    def test_patch_checks_merged_contact_invariant_and_field_allowlist(self):
        current = {
            "full_name": "Lead",
            "email": "lead@example.com",
            "phone": None,
            "source": "manual",
            "notes": None,
            "assignee_membership_id": None,
        }
        for values in ({"email": None}, {}, {"branch_id": None}, {"full_name": "\n"}):
            with self.subTest(values=values), self.assertRaises(ValueError):
                validate_patch(values, current)
        both_contacts = current | {"phone": "+201001234567"}
        self.assertIsNone(validate_patch({"email": None}, both_contacts)["email"])

    def test_notes_preserve_newlines_and_tabs_but_reject_other_controls(self):
        scope = WORKSPACE_WIDE_SCOPE
        lead = validate_create(
            {
                "full_name": "Lead",
                "email": "lead@example.com",
                "notes": "first line\nsecond\tcolumn",
            },
            actor_scope=scope,
        )
        self.assertEqual(lead["notes"], "first line\nsecond\tcolumn")
        for invalid in ("line\rcarriage", "line\x00null", "line\u202eoverride"):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                validate_create(
                    {"full_name": "Lead", "email": "lead@example.com", "notes": invalid},
                    actor_scope=scope,
                )

    def test_revision_tag_is_single_strong_positive_revision(self):
        self.assertEqual(format_etag(12), '"v12"')
        self.assertEqual(parse_etag('"v12"'), 12)
        for invalid in (None, "*", 'W/"v1"', '"v0"', '"v1", "v2"', '"v01"'):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                parse_etag(invalid)

    def test_workspace_wide_scope_can_create_unscoped_lead(self):
        lead = validate_create(
            {"full_name": "Lead", "email": "lead@example.com"},
            actor_scope=WORKSPACE_WIDE_SCOPE,
        )
        self.assertIsNone(lead["branch_id"])
        self.assertIsNone(lead["department_id"])
