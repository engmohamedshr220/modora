import unittest

from apps.crm.domain.pipeline import (
    default_stages,
    normalize_code,
    normalize_label,
    validate_stages,
)


class PipelinePolicyTests(unittest.TestCase):
    def test_defaults_and_order(self):
        stages = default_stages()
        self.assertEqual(
            [s["code"] for s in stages], ["qualified", "proposal", "negotiation", "won", "lost"]
        )
        self.assertEqual([s["position"] for s in stages], [0, 1, 2, None, None])

    def test_code_and_labels(self):
        self.assertEqual(normalize_code("new-stage-1"), "new-stage-1")
        self.assertEqual(normalize_label("  Cafe\u0301  "), "Café")
        for value in ("", "Bad", "-bad", "a--b", "x" * 49):
            with self.subTest(value=value), self.assertRaises(ValueError):
                normalize_code(value)
        for value in ("", "a\u202eb", "mdc_" + "a" * 43, "x" * 81):
            with self.subTest(value=value), self.assertRaises(ValueError):
                normalize_label(value)

    def test_complete_stage_set_and_dense_order(self):
        existing = default_stages()[:3]
        proposal = [
            {k: s[k] for k in ("code", "label_en", "label_ar", "state", "position")}
            for s in existing
        ]
        self.assertEqual(validate_stages(proposal, existing), proposal)
        for invalid in (
            proposal[:-1],
            proposal + [proposal[0]],
            [s | {"state": "archived", "position": None} for s in proposal],
            [proposal[0] | {"position": 2}, *proposal[1:]],
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                validate_stages(invalid, existing)

    def test_zero_revision_and_strong_tags(self):
        from apps.crm.domain.pipeline import parse_etag

        self.assertEqual(parse_etag('"v0"'), 0)
        for value in ('"v01"', 'W/"v0"', "*", '"v1", "v2"'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                parse_etag(value)
