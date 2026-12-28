"""Pure domain policy tests for P6.02 branches, departments, and ActorScope."""

from __future__ import annotations

import ast
import unittest
from pathlib import Path
from uuid import uuid4

from apps.integrations.domain.credentials import (
    BRANCHES_READ,
    BRANCHES_WRITE,
    SCOPE_BITS,
    mask_scopes,
    scope_mask,
)
from apps.integrations.domain.webhooks import ALLOWED_EVENT_TYPES
from apps.workspaces.domain.audit import (
    BRANCH_ARCHIVED,
    BRANCH_CREATED,
    BRANCH_UPDATED,
    DEPARTMENT_ARCHIVED,
    DEPARTMENT_CREATED,
    DEPARTMENT_UPDATED,
    MEMBERSHIP_SCOPE_UPDATED,
)
from apps.workspaces.domain.organization import (
    WORKSPACE_WIDE_SCOPE,
    ActorScope,
    format_org_etag,
    parse_org_etag,
    scope_allows_branch,
    scope_allows_department,
    scope_allows_target,
    validate_org_code,
    validate_org_name,
    validate_org_status_filter,
    validate_scope_hierarchy,
)
from apps.workspaces.domain.permissions import (
    READ_BRANCHES,
    READ_DEPARTMENTS,
    WRITE_BRANCHES,
    WRITE_DEPARTMENTS,
    roles_granting,
)
from apps.workspaces.domain.support_access import ALLOWED_AUDIT_ACTIONS


class OrganizationDomainPolicyTests(unittest.TestCase):
    def test_domain_module_has_no_django_imports(self):
        source = Path("apps/workspaces/domain/organization.py").read_text()
        tree = ast.parse(source)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertFalse(alias.name.startswith("django"))
            elif isinstance(node, ast.ImportFrom) and node.module:
                self.assertFalse(node.module.startswith("django"))
                self.assertFalse(node.module.startswith("apps."))

    def test_name_and_code_validation(self):
        self.assertEqual(
            validate_org_name({"en": "  Cairo Branch  ", "ar": "فرع القاهرة"}),
            {"en": "Cairo Branch", "ar": "فرع القاهرة"},
        )
        self.assertEqual(validate_org_name({"en": "Only EN"}), {"en": "Only EN"})
        for bad_name in ({}, {"en": "   "}, {"fr": "Paris"}, "Cairo", {"en": "a" * 121}):
            with self.subTest(bad_name=bad_name), self.assertRaises(ValueError):
                validate_org_name(bad_name)

        self.assertEqual(validate_org_code("  Cairo_01  "), "cairo_01")
        for bad_code in ("", "-bad", "has space", "a" * 33, "عربي"):
            with self.subTest(bad_code=bad_code), self.assertRaises(ValueError):
                validate_org_code(bad_code)

        self.assertIsNone(validate_org_status_filter(None))
        self.assertEqual(validate_org_status_filter("active"), "active")
        self.assertEqual(validate_org_status_filter("archived"), "archived")
        with self.assertRaises(ValueError):
            validate_org_status_filter("deleted")

    def test_etag_and_hierarchy_validation(self):
        self.assertEqual(format_org_etag(1), '"v1"')
        self.assertEqual(parse_org_etag('"v42"'), 42)
        for bad_etag in ('"v0"', "v1", '"abc"', ""):
            with self.subTest(bad_etag=bad_etag), self.assertRaises(ValueError):
                parse_org_etag(bad_etag)

        b1, d1 = uuid4(), uuid4()
        validate_scope_hierarchy(None, None)
        validate_scope_hierarchy(b1, None)
        validate_scope_hierarchy(b1, d1)
        with self.assertRaises(ValueError):
            validate_scope_hierarchy(None, d1)

    def test_scope_matrix(self):
        b1, b2 = uuid4(), uuid4()
        d1, d2, d3 = uuid4(), uuid4(), uuid4()

        # Workspace-wide allows everything
        for tb, td in ((None, None), (b1, None), (b1, d1), (b2, d3)):
            self.assertTrue(
                scope_allows_target(WORKSPACE_WIDE_SCOPE, branch_id=tb, department_id=td)
            )
        self.assertTrue(scope_allows_branch(WORKSPACE_WIDE_SCOPE, b1))
        self.assertTrue(
            scope_allows_department(WORKSPACE_WIDE_SCOPE, branch_id=b1, department_id=d1)
        )

        # Branch-scoped allows B1 with any dept, denies unscoped & B2
        branch_scope = ActorScope(uuid4(), "receptionist", b1, None, False)
        self.assertFalse(scope_allows_target(branch_scope, branch_id=None, department_id=None))
        self.assertTrue(scope_allows_target(branch_scope, branch_id=b1, department_id=None))
        self.assertTrue(scope_allows_target(branch_scope, branch_id=b1, department_id=d1))
        self.assertTrue(scope_allows_target(branch_scope, branch_id=b1, department_id=d2))
        self.assertFalse(scope_allows_target(branch_scope, branch_id=b2, department_id=d3))
        self.assertTrue(scope_allows_branch(branch_scope, b1))
        self.assertFalse(scope_allows_branch(branch_scope, b2))
        self.assertTrue(scope_allows_department(branch_scope, branch_id=b1, department_id=d2))
        self.assertFalse(scope_allows_department(branch_scope, branch_id=b2, department_id=d3))

        # Department-scoped allows ONLY (B1, D1)
        dept_scope = ActorScope(uuid4(), "provider", b1, d1, False)
        self.assertFalse(scope_allows_target(dept_scope, branch_id=None, department_id=None))
        self.assertFalse(scope_allows_target(dept_scope, branch_id=b1, department_id=None))
        self.assertTrue(scope_allows_target(dept_scope, branch_id=b1, department_id=d1))
        self.assertFalse(scope_allows_target(dept_scope, branch_id=b1, department_id=d2))
        self.assertFalse(scope_allows_target(dept_scope, branch_id=b2, department_id=d3))
        self.assertTrue(scope_allows_branch(dept_scope, b1))
        self.assertFalse(scope_allows_branch(dept_scope, b2))
        self.assertTrue(scope_allows_department(dept_scope, branch_id=b1, department_id=d1))
        self.assertFalse(scope_allows_department(dept_scope, branch_id=b1, department_id=d2))

    def test_permissions_audit_scopes_and_events(self):
        self.assertEqual(
            roles_granting(READ_BRANCHES), frozenset({"owner", "receptionist", "provider"})
        )
        self.assertEqual(
            roles_granting(READ_DEPARTMENTS), frozenset({"owner", "receptionist", "provider"})
        )
        self.assertEqual(roles_granting(WRITE_BRANCHES), frozenset({"owner"}))
        self.assertEqual(roles_granting(WRITE_DEPARTMENTS), frozenset({"owner"}))

        for action in (
            BRANCH_CREATED,
            BRANCH_UPDATED,
            BRANCH_ARCHIVED,
            DEPARTMENT_CREATED,
            DEPARTMENT_UPDATED,
            DEPARTMENT_ARCHIVED,
            MEMBERSHIP_SCOPE_UPDATED,
        ):
            self.assertIn(action, ALLOWED_AUDIT_ACTIONS)
            self.assertIn(action, ALLOWED_EVENT_TYPES)

        self.assertEqual(SCOPE_BITS[BRANCHES_READ], 4096)
        self.assertEqual(SCOPE_BITS[BRANCHES_WRITE], 8192)
        self.assertEqual(scope_mask([BRANCHES_READ, BRANCHES_WRITE]), 12288)
        self.assertEqual(mask_scopes(12288), (BRANCHES_READ, BRANCHES_WRITE))
