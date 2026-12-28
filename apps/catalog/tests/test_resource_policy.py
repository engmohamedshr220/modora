import unittest
from uuid import uuid4

from apps.catalog.domain.resources import (
    RESOURCE_ACTIONS,
    RESOURCE_STATUSES,
    RESOURCE_TYPES,
    next_resource_status,
    resolve_resource_scope,
    validate_resource_code,
    validate_resource_create,
    validate_resource_patch,
    validate_resource_status_filter,
    validate_resource_type,
)


class ResourcePolicyTests(unittest.TestCase):
    def test_code_normalization_and_validation(self):
        self.assertEqual(validate_resource_code("Pitch-1"), "pitch-1")
        self.assertEqual(validate_resource_code("  ROOM_A  "), "room_a")
        self.assertEqual(validate_resource_code("a"), "a")
        for bad in ("", "   ", "-bad", "_bad", "bad code", "bad.code", "a" * 33, 123, None, "ملعب"):
            with self.subTest(code=bad), self.assertRaises(ValueError):
                validate_resource_code(bad)

    def test_resource_type_and_status_filter(self):
        for rtype in RESOURCE_TYPES:
            self.assertEqual(validate_resource_type(rtype), rtype)
        for bad in ("", "pool", "COURT", None, 1):
            with self.subTest(rtype=bad), self.assertRaises(ValueError):
                validate_resource_type(bad)
        for status in RESOURCE_STATUSES:
            self.assertEqual(validate_resource_status_filter(status), status)
        for bad in ("", "deleted", "ACTIVE", None):
            with self.subTest(status=bad), self.assertRaises(ValueError):
                validate_resource_status_filter(bad)

    def test_validate_create_and_patch(self):
        loc_id = str(uuid4())
        normalized, errors = validate_resource_create(
            {
                "location_id": loc_id,
                "name": {"en": "Pitch 1", "ar": "ملعب 1"},
                "code": "PITCH-1",
                "resource_type": "court",
                "description": {"en": "Outdoor\nturf"},
            }
        )
        self.assertEqual(errors, [])
        self.assertEqual(str(normalized["location_id"]), loc_id)
        self.assertEqual(normalized["code"], "pitch-1")
        self.assertEqual(normalized["resource_type"], "court")
        self.assertEqual(normalized["description"], {"en": "Outdoor\nturf"})

        # Status is strictly rejected in create and patch
        _, create_err = validate_resource_create(
            {
                "location_id": loc_id,
                "name": {"en": "Pitch 1"},
                "code": "pitch-1",
                "resource_type": "court",
                "status": "inactive",
            }
        )
        self.assertEqual(create_err, [("body", "invalid")])

        _, patch_err = validate_resource_patch({"status": "archived"})
        self.assertEqual(patch_err, [("body", "invalid")])

        # Empty patch rejected
        _, empty_err = validate_resource_patch({})
        self.assertEqual(empty_err, [("body", "invalid")])

        # Missing required fields on create
        _, missing_err = validate_resource_create({"code": "pitch-1"})
        missing_fields = {f for f, _ in missing_err}
        self.assertEqual(missing_fields, {"location_id", "name", "resource_type"})

    def test_scope_coherence_matrix(self):
        b1, b2, d1, d2 = uuid4(), uuid4(), uuid4(), uuid4()

        # Unscoped location (None, None)
        self.assertEqual(
            resolve_resource_scope(
                location_branch_id=None,
                location_department_id=None,
                explicit_branch_present=False,
                explicit_branch_id=None,
                explicit_department_present=False,
                explicit_department_id=None,
            ),
            (None, None),
        )
        self.assertEqual(
            resolve_resource_scope(
                location_branch_id=None,
                location_department_id=None,
                explicit_branch_present=True,
                explicit_branch_id=b1,
                explicit_department_present=True,
                explicit_department_id=d1,
            ),
            (b1, d1),
        )
        with self.assertRaises(ValueError) as ctx:
            resolve_resource_scope(
                location_branch_id=None,
                location_department_id=None,
                explicit_branch_present=False,
                explicit_branch_id=None,
                explicit_department_present=True,
                explicit_department_id=d1,
            )
        self.assertEqual(str(ctx.exception), "department_id")

        # Branch-scoped location (b1, None)
        self.assertEqual(
            resolve_resource_scope(
                location_branch_id=b1,
                location_department_id=None,
                explicit_branch_present=False,
                explicit_branch_id=None,
                explicit_department_present=False,
                explicit_department_id=None,
            ),
            (b1, None),
        )
        self.assertEqual(
            resolve_resource_scope(
                location_branch_id=b1,
                location_department_id=None,
                explicit_branch_present=False,
                explicit_branch_id=None,
                explicit_department_present=True,
                explicit_department_id=d1,
            ),
            (b1, d1),
        )
        for bad_branch in (None, b2):
            with self.assertRaises(ValueError) as ctx:
                resolve_resource_scope(
                    location_branch_id=b1,
                    location_department_id=None,
                    explicit_branch_present=True,
                    explicit_branch_id=bad_branch,
                    explicit_department_present=False,
                    explicit_department_id=None,
                )
            self.assertEqual(str(ctx.exception), "branch_id")

        # Department-scoped location (b1, d1)
        self.assertEqual(
            resolve_resource_scope(
                location_branch_id=b1,
                location_department_id=d1,
                explicit_branch_present=False,
                explicit_branch_id=None,
                explicit_department_present=False,
                explicit_department_id=None,
            ),
            (b1, d1),
        )
        with self.assertRaises(ValueError) as ctx:
            resolve_resource_scope(
                location_branch_id=b1,
                location_department_id=d1,
                explicit_branch_present=False,
                explicit_branch_id=None,
                explicit_department_present=True,
                explicit_department_id=d2,
            )
        self.assertEqual(str(ctx.exception), "department_id")
        with self.assertRaises(ValueError) as ctx:
            resolve_resource_scope(
                location_branch_id=b1,
                location_department_id=d1,
                explicit_branch_present=True,
                explicit_branch_id=b2,
                explicit_department_present=True,
                explicit_department_id=d1,
            )
        self.assertEqual(str(ctx.exception), "branch_id")

    def test_state_transition_matrix(self):
        expected = {
            ("active", "deactivate"): "inactive",
            ("active", "archive"): "archived",
            ("inactive", "activate"): "active",
            ("inactive", "archive"): "archived",
        }
        for status in RESOURCE_STATUSES:
            for action in RESOURCE_ACTIONS:
                if (status, action) in expected:
                    self.assertEqual(
                        next_resource_status(status, action), expected[(status, action)]
                    )
                else:
                    with self.subTest(status=status, action=action), self.assertRaises(ValueError):
                        next_resource_status(status, action)
        with self.assertRaises(ValueError):
            next_resource_status("active", "delete")
        with self.assertRaises(ValueError):
            next_resource_status("unknown", "archive")
