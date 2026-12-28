import unittest
from uuid import uuid4

from apps.catalog.domain.providers import (
    validate_assignment_create,
    validate_provider_create,
    validate_provider_patch,
)
from apps.integrations.domain.webhooks import ALLOWED_EVENT_TYPES
from apps.workspaces.domain.permissions import READ_PROVIDERS, WRITE_PROVIDERS, roles_granting


class ProviderPolicyTests(unittest.TestCase):
    def test_provider_create_and_patch(self):
        _, errors = validate_provider_create({}, allow_link_current_member=True)
        self.assertEqual(errors, [("display_name", "required")])

        _, errors = validate_provider_create(
            {"display_name": {"en": "Dr. A"}, "link_current_member": True},
            allow_link_current_member=False,
        )
        self.assertEqual(errors, [("link_current_member", "invalid")])

        _, errors = validate_provider_create(
            {
                "display_name": {"en": "Dr. A"},
                "link_current_member": True,
                "membership_id": str(uuid4()),
            },
            allow_link_current_member=True,
        )
        self.assertEqual(errors, [("body", "invalid")])

        normalized, errors = validate_provider_create(
            {"display_name": {"en": "Dr. A", "ar": "د. أ"}, "link_current_member": True},
            allow_link_current_member=True,
        )
        self.assertEqual(errors, [])
        self.assertTrue(normalized["link_current_member"])

        _, errors = validate_provider_patch({})
        self.assertEqual(errors, [("body", "invalid")])

        normalized_patch, errors = validate_provider_patch({"is_active": False})
        self.assertEqual(errors, [])
        self.assertEqual(normalized_patch, {"is_active": False})

    def test_assignment_create_validation(self):
        _, errors = validate_assignment_create({})
        self.assertEqual(
            errors,
            [
                ("provider_id", "required"),
                ("service_id", "required"),
                ("location_id", "required"),
            ],
        )

        _, errors = validate_assignment_create(
            {
                "provider_id": str(uuid4()).upper(),
                "service_id": "not-a-uuid",
                "location_id": str(uuid4()),
            }
        )
        self.assertEqual(errors, [("provider_id", "invalid"), ("service_id", "invalid")])

    def test_shared_registries(self):
        self.assertEqual(
            roles_granting(READ_PROVIDERS), frozenset({"owner", "receptionist", "provider"})
        )
        self.assertEqual(roles_granting(WRITE_PROVIDERS), frozenset({"owner"}))
        for ev in (
            "provider.created",
            "provider.updated",
            "provider.assigned",
            "provider.unassigned",
        ):
            self.assertIn(ev, ALLOWED_EVENT_TYPES)
