from django.test import SimpleTestCase

from apps.workspaces.domain.provisioning import InvalidWorkspace, validate_workspace


class PolicyTests(SimpleTestCase):
    def test_names(self):
        self.assertEqual(validate_workspace("  عيادة  ", "ar").name, "عيادة")
        self.assertEqual(validate_workspace(" e\u0301 ", "en").name, "é")
        self.assertEqual(len(validate_workspace("a" * 120, "en").name), 120)
        for name in (
            "",
            "a" * 121,
            "a\x00b",
            "a\ud800b",
            "a\u061cb",
            "a\u200fb",
            "a\u202eb",
            "a\u2066b",
        ):
            with self.subTest(name=ascii(name)), self.assertRaises(InvalidWorkspace):
                validate_workspace(name, "en")
        with self.assertRaises(InvalidWorkspace):
            validate_workspace("Clinic", "fr")
