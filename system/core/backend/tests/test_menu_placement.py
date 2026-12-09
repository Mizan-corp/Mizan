"""A menu arranges screens; it never hides an installed module.

Pins the resolver rule (2026-12-09): whatever the resolved menu came from - the activity's own
layout or a workspace's saved role layout - a screen of an installed module the role may open is
in the menu. It goes into the group the screen declares, else into one shared fallback group, and
it is never added twice. The Help Desk is the case that found it: the module was installed and its
screen worked, but nineteen activity layouts never placed it and a saved layout hid it.
"""
import unittest

from app.framework import screens

def _perms():
    """Every permission any screen declares, so installation is the only filter under test."""
    cat, _ = screens.catalogue()
    return frozenset(p for s in cat.values() if s.get("permission") for p in s["permission"].split("|"))


ALL = _perms()


def _modules():
    from app.framework.loader import manifest_index

    return [m for m, body in manifest_index().items() if body.get("status") != "planned"]


def _paths(out):
    return [item["path"] for group in out["menu"] for item in group["items"]]


def _group_of(out, path):
    return next(g for g in out["menu"] if any(i["path"] == path for i in g["items"]))


class PlacementTests(unittest.TestCase):
    def test_an_activity_that_places_the_screen_keeps_its_own_group(self):
        out = screens.resolve({}, "general", "owner", ALL, _modules())
        self.assertEqual(_paths(out).count("/helpdesk"), 1)
        self.assertEqual(_group_of(out, "/helpdesk")["id"], "helpdesk")
        self.assertEqual(_group_of(out, "/helpdesk")["label"], "الخدمات والدعم")

    def test_an_activity_that_never_placed_it_still_shows_it(self):
        out = screens.resolve({}, "retail", "owner", ALL, _modules())
        self.assertEqual(_paths(out).count("/helpdesk"), 1)
        # The group the screen declares in its manifest, not a group invented for the module.
        self.assertEqual(_group_of(out, "/helpdesk")["id"], "helpdesk")
        self.assertEqual(_group_of(out, "/helpdesk")["label"], "الخدمات والدعم")

    def test_a_saved_role_layout_that_predates_the_install_does_not_hide_it(self):
        layout = {"menu": [{"id": "main", "label": "التشغيل والعمليات",
                            "items": [{"screen": "core.home"}]}]}
        out = screens.resolve(layout, "retail", "owner", ALL, _modules())
        self.assertTrue(out["custom"])
        self.assertEqual(_paths(out).count("/helpdesk"), 1)
        self.assertIn("/helpdesk", _paths(out))

    def test_a_screen_that_declares_no_group_lands_in_the_shared_fallback(self):
        out = screens.resolve({}, "retail", "owner", ALL, _modules())
        appended = [g for g in out["menu"] if g["id"] == screens.FALLBACK_GROUP[0]]
        self.assertTrue(appended, "some screen of this activity is unplaced")
        self.assertEqual(appended[0]["label"], screens.FALLBACK_GROUP[1])
        # One fallback group for every module, never one group per module.
        self.assertEqual([g["id"] for g in out["menu"]].count(screens.FALLBACK_GROUP[0]), 1)

    def test_no_screen_appears_twice_and_no_path_repeats(self):
        for activity in (None, "general", "retail", "maintenance", "salon"):
            out = screens.resolve({}, activity, "owner", ALL, _modules())
            paths = _paths(out)
            self.assertEqual(len(paths), len(set(paths)), activity)
            ids = [g["id"] for g in out["menu"]]
            self.assertEqual(len(ids), len(set(ids)), activity)

    def test_the_home_and_the_index_screen_are_left_to_the_shell(self):
        # A menu that places neither: the shell features the role's home and always links to the
        # index screen, so the resolver does not also append them as ordinary entries.
        layout = {"home": "pos.pos",
                  "menu": [{"id": "main", "label": "التشغيل والعمليات",
                            "items": [{"screen": "core.settings"}]}]}
        out = screens.resolve(layout, "retail", "owner", ALL, _modules())
        self.assertEqual(out["home"], "/pos")
        self.assertNotIn("/pos", _paths(out))
        self.assertNotIn("/", _paths(out))
        # Nothing else the module offers is dropped by that exemption.
        self.assertIn("/helpdesk", _paths(out))

    def test_an_uninstalled_module_and_a_forbidden_screen_are_not_added(self):
        out = screens.resolve({}, "retail", "owner", ALL, ["core"])
        self.assertNotIn("/helpdesk", _paths(out))
        out = screens.resolve({}, "retail", "owner", frozenset(), _modules())
        self.assertNotIn("/helpdesk", _paths(out))

    def test_the_output_still_fits_the_response_schema(self):
        from app.framework.layout_schema import resolved_screens

        for activity in (None, "general", "retail"):
            resolved_screens(screens.resolve({}, activity, "owner", ALL, _modules()))


if __name__ == "__main__":
    unittest.main()
