import unittest

from apps.catalog.domain.publishing import validate_public_slug, validate_publishable
from apps.integrations.domain.webhooks import ALLOWED_EVENT_TYPES
from apps.workspaces.domain.permissions import PUBLISH_PROFILE, roles_granting


class PublishingPolicyTests(unittest.TestCase):
    def test_public_slug_and_publishable_validation(self):
        self.assertEqual(validate_public_slug("dr-layla"), "dr-layla")
        self.assertIsNone(validate_public_slug("INVALID"))
        self.assertIsNone(validate_public_slug("ab"))

        errors = validate_publishable(
            slug="dr-layla",
            display_name={"en": "Dr. Layla"},
            active_public_locations_count=1,
            active_public_services_count=1,
        )
        self.assertEqual(errors, [])

        missing = validate_publishable(
            slug="dr-layla",
            display_name={"en": "Dr. Layla"},
            active_public_locations_count=0,
            active_public_services_count=0,
        )
        self.assertEqual(missing, [("locations", "required"), ("services", "required")])

    def test_shared_registries(self):
        self.assertEqual(roles_granting(PUBLISH_PROFILE), frozenset({"owner"}))
        self.assertIn("profile.published", ALLOWED_EVENT_TYPES)
        self.assertIn("profile.unpublished", ALLOWED_EVENT_TYPES)
