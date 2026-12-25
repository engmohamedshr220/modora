import unittest

from apps.catalog.domain.profile import (
    MAX_BIO_LENGTH,
    MAX_DISPLAY_NAME_LENGTH,
    MAX_HEADLINE_LENGTH,
    format_etag,
    parse_etag,
    validate_bilingual_text,
    validate_profile_patch,
    validate_slug,
)
from apps.integrations.domain.credentials import (
    CATALOG_READ,
    CATALOG_WRITE,
    READ,
    WRITE,
    mask_scopes,
    scope_mask,
)
from apps.integrations.domain.webhooks import ALLOWED_EVENT_TYPES
from apps.workspaces.domain.permissions import READ_PROFILE, WRITE_PROFILE, roles_granting


class ProfilePolicyTests(unittest.TestCase):
    def test_slug_validation(self):
        self.assertEqual(validate_slug("dr-layla-1"), "dr-layla-1")
        self.assertEqual(validate_slug("abc"), "abc")
        self.assertEqual(validate_slug("a" * 64), "a" * 64)
        for bad in (
            None,
            123,
            "",
            "ab",
            "a" * 65,
            "-abc",
            "abc-",
            "a--b",
            "Dr-Layla",
            "dr_layla",
            " dr-layla",
            "dr-layla ",
            "دكتور",
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                validate_slug(bad)

    def test_bilingual_text_validation(self):
        self.assertEqual(
            validate_bilingual_text(
                {"ar": "  د. ليلى ", "en": "Dr. Layla"},
                required=True,
                max_length=MAX_DISPLAY_NAME_LENGTH,
            ),
            {"ar": "د. ليلى", "en": "Dr. Layla"},
        )
        self.assertEqual(
            validate_bilingual_text(
                {"en": "   ", "ar": "عيادة"},
                required=True,
                max_length=MAX_DISPLAY_NAME_LENGTH,
            ),
            {"ar": "عيادة"},
        )
        self.assertEqual(
            validate_bilingual_text({}, required=False, max_length=MAX_HEADLINE_LENGTH),
            {},
        )
        with self.assertRaises(ValueError):
            validate_bilingual_text({}, required=True, max_length=MAX_DISPLAY_NAME_LENGTH)
        with self.assertRaises(ValueError):
            validate_bilingual_text(
                {"fr": "Bonjour"}, required=False, max_length=MAX_HEADLINE_LENGTH
            )
        with self.assertRaises(ValueError):
            validate_bilingual_text(
                {"en": "x" * (MAX_BIO_LENGTH + 1)},
                required=False,
                max_length=MAX_BIO_LENGTH,
                allow_newlines=True,
            )

    def test_patch_validation_rejects_status_and_requires_fields_on_create(self):
        _, errors = validate_profile_patch({}, creating=True)
        self.assertEqual(errors, [("body", "invalid")])

        _, errors = validate_profile_patch({"slug": "dr-layla"}, creating=True)
        self.assertEqual(errors, [("display_name", "required")])

        _, errors = validate_profile_patch(
            {"slug": "dr-layla", "display_name": {"en": "Dr. Layla"}, "status": "published"},
            creating=True,
        )
        self.assertEqual(errors, [("body", "invalid")])

        normalized, errors = validate_profile_patch(
            {"headline": {"en": "Consultant"}},
            creating=False,
        )
        self.assertEqual(errors, [])
        self.assertEqual(normalized, {"headline": {"en": "Consultant"}})

    def test_etag_roundtrip(self):
        self.assertEqual(format_etag(1), '"v1"')
        self.assertEqual(parse_etag('"v1"'), 1)
        self.assertEqual(parse_etag("*"), "*")
        for bad in ("", "v1", '"v0"', '"v-1"', '"workspace-v1:x"'):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                parse_etag(bad)

    def test_shared_registries(self):
        self.assertEqual(roles_granting(READ_PROFILE), frozenset({"owner"}))
        self.assertEqual(roles_granting(WRITE_PROFILE), frozenset({"owner"}))
        self.assertEqual(scope_mask([CATALOG_READ]), 4)
        self.assertEqual(scope_mask([CATALOG_WRITE]), 8)
        self.assertEqual(scope_mask([CATALOG_READ, CATALOG_WRITE]), 12)
        self.assertEqual(mask_scopes(15), (CATALOG_READ, CATALOG_WRITE, READ, WRITE))
        self.assertIn("profile.updated", ALLOWED_EVENT_TYPES)
