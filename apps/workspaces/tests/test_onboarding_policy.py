import unittest

from apps.integrations.domain.webhooks import ALLOWED_EVENT_TYPES
from apps.workspaces.domain.onboarding import (
    validate_draft_payload,
    validate_onboarding_confirm,
    validate_onboarding_patch,
    validate_selected_modules,
)
from apps.workspaces.domain.permissions import READ_ONBOARDING, WRITE_ONBOARDING, roles_granting


class OnboardingPolicyTests(unittest.TestCase):
    def test_selected_modules_and_draft_payload(self):
        self.assertEqual(
            validate_selected_modules(
                ["service_catalog", "professional_profile"], require_non_empty=True
            ),
            ["professional_profile", "service_catalog"],
        )
        with self.assertRaises(ValueError):
            validate_selected_modules([], require_non_empty=True)
        with self.assertRaises(ValueError):
            validate_selected_modules(["unknown_mod"], require_non_empty=False)
        with self.assertRaises(ValueError):
            validate_selected_modules(
                ["service_catalog", "service_catalog"], require_non_empty=False
            )

        self.assertEqual(validate_draft_payload({"note": "hi"}), {"note": "hi"})
        with self.assertRaises(ValueError):
            validate_draft_payload({"big": "x" * 9000})

    def test_patch_and_confirm_validation(self):
        _, errors = validate_onboarding_patch({})
        self.assertEqual(errors, [("body", "invalid")])

        _, errors = validate_onboarding_patch({"current_step": "clinical_intake"})
        self.assertEqual(errors, [("current_step", "invalid")])

        normalized, errors = validate_onboarding_patch(
            {"current_step": "modules", "selected_modules": ["service_catalog"]}
        )
        self.assertEqual(errors, [])
        self.assertEqual(normalized["current_step"], "modules")

        normalized_confirm, errors = validate_onboarding_confirm({})
        self.assertEqual(errors, [])
        self.assertEqual(normalized_confirm, {})

    def test_shared_registries(self):
        self.assertEqual(roles_granting(READ_ONBOARDING), frozenset({"owner"}))
        self.assertEqual(roles_granting(WRITE_ONBOARDING), frozenset({"owner"}))
        self.assertIn("onboarding.confirmed", ALLOWED_EVENT_TYPES)
