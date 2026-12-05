"""Sticky header: the theme flag round-trips, refuses non-booleans, and the renderer ships the rule."""
import unittest

from app.platform.site import render, service


class StickyHeaderTests(unittest.TestCase):
    def test_flag_round_trips(self):
        self.assertEqual(service.check_settings({"header": {"sticky": True}})["header"]["sticky"], True)
        self.assertEqual(service.check_settings({"header": {"sticky": False}})["header"]["sticky"], False)

    def test_flag_absent_by_default(self):
        self.assertNotIn("sticky", service.check_settings({"header": {"brand": "x"}})["header"])

    def test_refuses_non_boolean(self):
        for bad in ("yes", 1, None, [], {}):
            with self.assertRaises(Exception):
                service.check_settings({"header": {"sticky": bad}})

    def test_renderer_ships_the_sticky_rule(self):
        self.assertIn(".mz-site-header.mz-sticky{position:sticky;top:0;z-index:30;background:var(--background,#FAF6F0)}", render._BASE_CSS)


if __name__ == "__main__":
    unittest.main()
