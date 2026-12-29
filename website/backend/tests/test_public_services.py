"""The visitor route's side of the services catalogue (Help Desk on the site).

Pins that the block's data comes from the Help Desk module's own consent-scoped
collection provider and nothing else: the module's publication selection decides
what exists, an unreadable or unavailable selection reads as nothing, and the
mapping keeps exactly the three consented fields.
"""
import os
import re
import sys
import types
import unittest
import uuid
from pathlib import Path
from unittest.mock import AsyncMock, patch

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
os.environ.setdefault('PUBLIC_SITE_HOST', 'sites.example')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'system' / 'core' / 'backend'))

from app.framework.storefront_runtime import SourceUnavailable
from website_api.routers import public_pages as pp

TID = uuid.uuid4()
_PROVIDERS = 'app.activities.general.modules.helpdesk.storefront.provider.helpdesk_providers'
_MODULES = 'app.framework.activation.get_active_modules'


def provider_returning(rows=None, error=None):
    async def _read(context, limit):
        if error is not None:
            raise error
        return rows or []

    return lambda db: (types.SimpleNamespace(read=_read),)


class ServicesItemsTests(unittest.IsolatedAsyncioTestCase):
    async def test_the_page_says_from_only_of_a_price_that_starts_somewhere(self):
        from app.platform.site.render import render_page

        rows = [{"item_key": str(uuid.uuid4()), "name": name, "description": None, "starting_price": price, "price_kind": kind}
                for name, price, kind in (("قياس ضغط", "150 ج.م", "starting_at"), ("حقن", "99.50 ج.م", "fixed"),
                                          ("توصيل دوا", "مجانًا", "fixed"), ("استشارة", None, "quote"))]
        with patch(_PROVIDERS, provider_returning(rows)), \
                patch(_MODULES, AsyncMock(return_value=[])):
            services = await pp._services_items(AsyncMock(), TID, language="ar")
        tree = {"type": "section", "id": "n_s", "children": [{"type": "columns", "id": "n_c", "children": [{"type": "column", "id": "n_o", "children": [
            {"type": "services_catalog", "id": "n_b", "version": 1, "content": {"ar": {"title": "خدماتنا"}}}]}]}]}
        html = render_page(tree, lang="ar", services=services, validate=False)
        self.assertEqual(re.findall(r'mz-service-price">([^<]*)<', html), ["يبدأ من: 150 ج.م", "99.50 ج.م", "مجانًا"])

    async def test_it_keeps_exactly_the_consented_fields(self):
        rows = [{"item_key": str(uuid.uuid4()), "name": "Bathroom repair",
                 "description": "Leaks and taps.", "starting_price": "350 EGP", "price_kind": "fixed",
                 "internal_note": "never published"}]
        with patch(_PROVIDERS, provider_returning(rows)), \
                patch(_MODULES, AsyncMock(return_value=[])):
            out = await pp._services_items(AsyncMock(), TID)
        self.assertEqual(out, {"items": [{"name": "Bathroom repair",
                                          "description": "Leaks and taps.",
                                          "starting_price": "350 EGP", "price_kind": "fixed"}]})

    async def test_a_name_only_publication_carries_no_description_or_price(self):
        rows = [{"item_key": str(uuid.uuid4()), "name": "Kitchen fitting",
                 "description": None, "starting_price": None}]
        with patch(_PROVIDERS, provider_returning(rows)), \
                patch(_MODULES, AsyncMock(return_value=[])):
            out = await pp._services_items(AsyncMock(), TID)
        self.assertEqual(out["items"][0], {"name": "Kitchen fitting",
                                           "description": None, "starting_price": None, "price_kind": None})

    async def test_an_unavailable_or_invalid_selection_reads_as_nothing(self):
        with patch(_PROVIDERS, provider_returning(error=SourceUnavailable("off"))), \
                patch(_MODULES, AsyncMock(return_value=[])):
            self.assertEqual(await pp._services_items(AsyncMock(), TID), {"items": []})
        with patch(_PROVIDERS, provider_returning(error=ValueError("bad row"))), \
                patch(_MODULES, AsyncMock(return_value=[])):
            self.assertEqual(await pp._services_items(AsyncMock(), TID), {"items": []})

    def test_services_the_owner_leaves_off_the_site_leave_no_empty_section(self):
        from app.platform.site.render import render_page

        def node(kind, n, *children, **content):
            return {"type": kind, "id": f"n_{n}", "version": 1, "settings": {}, "content": {"ar": content}, "children": list(children)}

        def band(n, *blocks):
            return node("section", f"sec{n}", node("columns", f"row{n}", node("column", f"col{n}", *blocks)))
        tree = band("0root", band("1one", node("heading", "head1", text="أهلًا")),
                    band("2two", node("services_catalog", "list1", title="خدماتنا"), node("button", "butt1", label="اطلب خدمة", href="/services")),
                    band("3ask", node("service_request", "form1", title="اطلب خدمة")))
        shown = render_page(tree, lang="ar", validate=False, services={"items": []})
        self.assertEqual((shown.count("mz-section"), "خدماتنا" in shown), (4, True))
        page = render_page(tree, lang="ar", validate=False, services={"items": [], "off": True})
        self.assertIn("أهلًا", page)
        self.assertEqual((page.count("mz-section"), "خدماتنا" in page, "اطلب خدمة" in page), (2, False, False))

    def test_the_block_is_found_wherever_it_sits_in_the_tree(self):
        self.assertTrue(pp._has_services_block({"type": "services_catalog"}))
        self.assertTrue(pp._has_services_block(
            {"type": "section", "children": [{"type": "columns", "children": [
                {"type": "services_catalog"}]}]}))
        self.assertFalse(pp._has_services_block(
            {"type": "section", "children": [{"type": "cart"}]}))


if __name__ == "__main__":
    unittest.main()
