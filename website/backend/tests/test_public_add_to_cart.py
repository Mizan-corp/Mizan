"""Add-to-cart on the public visitor route (store commerce slice 3b).

Pins the route wiring end to end: the visitor route passes the page's own
/cart add-action base into the render, so an add_to_cart node in a published
tree renders as a live plain-POST form (product id + honeypot + language on
the action). Card projection appending these nodes per rendered product card
is pinned in system/core/backend/tests/test_card_projection.py; the block's
render modes in tests/test_add_to_cart_block.py. DB is mocked like
test_public_pages.py.
"""
import types
import unittest
import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import os, sys
from pathlib import Path
os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
os.environ.setdefault('PUBLIC_SITE_HOST', 'mizan-studio-feature-test.vercel.app')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'system' / 'core' / 'backend'))

from app.core.config import settings
from website_api.routers import public_pages as pp

TID = uuid.UUID("a1b975ac-32ac-4813-9b35-e43069616c5f")
HOST = "mizan-studio-feature-test.vercel.app"
PRODUCT_A = "b2c975ac-32ac-4813-9b35-e43069616c5f"

_MODULES = 'website_api.routers.public_pages.get_active_modules'


def make_request(host=HOST, ip="203.0.113.10", query=None):
    return types.SimpleNamespace(headers={"host": host}, client=types.SimpleNamespace(host=ip),
                                 query_params=query or {}, cookies={})


def db_scripted(results):
    db = AsyncMock()
    items = iter(results)

    async def _exec(stmt, params=None):
        r = MagicMock()
        r.first.return_value = next(items)
        return r

    db.execute.side_effect = _exec
    db.connection.return_value = AsyncMock()
    return db


def activation_row(tstatus="active", tid=TID, allow_data=True, theme=None):
    return MagicMock(tid=tid, tstatus=tstatus, allow_data=allow_data, activation_theme=theme)


def add_tree(lang="en", label="Add to cart"):
    return {
        "id": "n_r000", "type": "section", "settings": {}, "content": {},
        "children": [{
            "id": "n_c000", "type": "columns", "settings": {}, "content": {},
            "children": [{
                "id": "n_c100", "type": "column", "settings": {}, "content": {},
                "children": [{
                    "id": "n_add0", "type": "add_to_cart", "settings": {"desktop": {}},
                    "content": {lang: {"label": label, "product": PRODUCT_A}},
                }],
            }],
        }],
    }


def page_with(tree, titles=None):
    return MagicMock(slug="shop", titles=titles or {"en": "Shop"}, published_tree=tree)


def ok_script(tree=None, titles=None, **row_kw):
    """bypass on, activation, bypass off, bind, page (same shape as
    test_public_pages.ok_script), then which of its products need a prescription."""
    return [None, activation_row(**row_kw), None, None, page_with(tree or add_tree(), titles), None]


class PublicAddToCartTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        pp._rate_hits.clear()
        self._saved_host = settings.PUBLIC_SITE_HOST
        settings.PUBLIC_SITE_HOST = HOST

    def tearDown(self):
        settings.PUBLIC_SITE_HOST = self._saved_host

    async def test_route_renders_live_add_form(self):
        db = db_scripted(ok_script())
        with patch(_MODULES, new=AsyncMock(return_value=[])):
            res = await pp.public_page("site", "shop", make_request(), db)
        html = res.body.decode()
        self.assertEqual(res.status_code, 200)
        self.assertIn('<form class="mz-addcart" method="post" action="/cart/site/shop/add?lang=en">', html)
        self.assertIn(f'<input type="hidden" name="product" value="{PRODUCT_A}">', html)
        self.assertIn('name="website" tabindex="-1" autocomplete="off"', html)
        self.assertIn(">Add to cart</button>", html)

    async def test_route_passes_the_pages_own_add_base(self):
        db = db_scripted(ok_script())
        seen = {}

        async def render(db_, page, theme, tid, canonical, **kwargs):
            seen.update(kwargs)
            return "<html>ok</html>"

        with patch(_MODULES, new=AsyncMock(return_value=[])), \
                patch.object(pp, "_render_public", new=render):
            res = await pp.public_page("site", "shop", make_request(), db)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(seen["cart_add_base"], "/cart/site/shop/add")

    async def test_arabic_render_uses_arabic_label_and_lang(self):
        tree = add_tree(lang="ar", label="أضف إلى السلة")
        db = db_scripted(ok_script(tree, titles={"en": "Shop", "ar": "المتجر"}))
        with patch(_MODULES, new=AsyncMock(return_value=[])):
            res = await pp.public_page("site", "shop", make_request(query={"lang": "ar"}), db)
        html = res.body.decode()
        self.assertEqual(res.status_code, 200)
        self.assertIn('action="/cart/site/shop/add?lang=ar"', html)
        self.assertIn("أضف إلى السلة", html)


if __name__ == "__main__":
    unittest.main()
