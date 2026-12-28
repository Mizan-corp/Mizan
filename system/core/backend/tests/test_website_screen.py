"""The Website screen: the sidebar entry that was missing.

The editor was reachable only by being handed /studio-preview.html?page=<id>: the
website module declared no screens at all, so the menu resolver had nothing to place
and /website was not a route the shell knew. The screen now lives in the module's
manifest, gated on the module being installed and on the role holding any of the site's areas (site.design,
site.orders, site.customers, site.messages, site.settings).

Pins both sides of the gate: offered when the module is installed and the role may
manage the site, and absent when either is missing, so no other tenant's menu changes.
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


class WebsiteScreenTests(unittest.TestCase):
    def test_offered_when_the_module_is_installed_and_the_role_may_manage_the_site(self):
        out = screens.resolve({}, "general", "owner", ALL, _modules())
        self.assertEqual(_paths(out).count("/website"), 1)
        group = next(g for g in out["menu"] if any(i["path"] == "/website" for i in g["items"]))
        self.assertEqual(group["label"], "الموقع")
        item = next(i for g in out["menu"] for i in g["items"] if i["path"] == "/website")
        self.assertEqual(item["label"], "الموقع")

    def test_not_offered_when_the_module_is_not_installed(self):
        # The tenant that does not have the site module must see no new menu item.
        modules = [m for m in _modules() if m != "website"]
        out = screens.resolve({}, "general", "owner", ALL, modules)
        self.assertNotIn("/website", _paths(out))

    def test_a_shop_without_it_is_offered_it_by_whoever_manages_the_settings(self):
        """Every shop finds «الموقع» in its menu; the page then has the one switch (28 Dec 2026)."""
        from app.catalog.sectors import OFFERED

        off = [m for m in _modules() if m != "website"]
        for activity in ["general", *OFFERED]:
            groups = screens.offers(activity, ALL | {"settings"}, off)
            self.assertEqual([(g["id"], g["label"], [i["path"] for i in g["items"]]) for g in groups],
                             [("website", "الموقع", ["/website"])], activity)
        self.assertEqual(screens.offers("retail", ALL | {"settings"}, _modules()), [])  # already on
        self.assertEqual(screens.offers("retail", ALL - {"settings"}, off), [])  # a cashier can't switch it on

    def test_not_offered_when_the_role_may_not_manage_the_site(self):
        perms = frozenset(p for p in ALL if not p.startswith("site."))
        out = screens.resolve({}, "general", "owner", perms, _modules())
        self.assertNotIn("/website", _paths(out))

    def test_a_saved_role_layout_that_predates_it_does_not_hide_it(self):
        # Same rule as the help desk: an arranged menu never hides a screen the role may open.
        layout = {"menu": [{"id": "main", "label": "التشغيل والعمليات",
                            "items": [{"screen": "core.home"}]}]}
        out = screens.resolve(layout, "general", "owner", ALL, _modules())
        self.assertEqual(_paths(out).count("/website"), 1)
