import unittest

from apps.crm.domain.deals import normalize_title, parse_etag, transition


class DealPolicyTests(unittest.TestCase):
    def test_title_normalization_and_rejection(self):
        self.assertEqual(normalize_title("  Cafe\u0301  "), "Café")
        for value in ("", "x" * 161, "line\nnext", "x\u2028y", "x\ud800"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                normalize_title(value)

    def test_strong_positive_etag(self):
        self.assertEqual(parse_etag('"v1"'), 1)
        for value in (None, "*", 'W/"v1"', '"v0"', '"v01"', '"v1", "v2"'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                parse_etag(value)

    def test_move_noop_terminal_and_archived(self):
        self.assertFalse(transition("won", "won", "won", "active"))
        self.assertTrue(transition("open", "qualified", "proposal", "active"))
        for args in (
            ("won", "won", "proposal", "active"),
            ("open", "qualified", "proposal", "archived"),
        ):
            with self.subTest(args=args), self.assertRaises(ValueError):
                transition(*args)
