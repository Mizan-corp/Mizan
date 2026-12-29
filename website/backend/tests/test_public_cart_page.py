"""The cart block on the public visitor route (store commerce slice).

Pins: with a cart block in the published tree, connected scope renders the
visitor's live cart re-priced through the consent-checked route reader
(never a posted or stored price); a line whose product stops being exposable
or loses its public price drops out silently; synthetic scope and a missing
or malformed cookie render the block's empty state without reading the cart
table; the set forms post back to the page's own /cart endpoint.
DB is mocked like test_public_pages.py.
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
PRODUCT_B = "c3d186ce-54ce-6035-b756-e64189827e71"
TOKEN = "a" * 43

_CARDS = 'app.activities.general.modules.inventory.storefront.cards.read_route_item'
_MODULES = 'website_api.routers.public_pages.get_active_modules'


def make_request(host=HOST, ip="203.0.113.10", cookie=None):
    headers = {"host": host}
    cookies = {"mizan_cart": cookie} if cookie else {}
    return types.SimpleNamespace(headers=headers, client=types.SimpleNamespace(host=ip),
                                 query_params={}, cookies=cookies)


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


def cart_tree():
    return {
        "id": "n_r000", "type": "section", "settings": {}, "content": {},
        "children": [{
            "id": "n_c000", "type": "columns", "settings": {}, "content": {},
            "children": [{
                "id": "n_c100", "type": "column", "settings": {}, "content": {},
                "children": [{
                    "id": "n_cart", "type": "cart",
                    "settings": {"desktop": {}},
                    "content": {"en": {"title": "Shopping cart", "empty_message": "Your cart is empty.",
                                       "qty_label": "Quantity", "update_label": "Update",
                                       "remove_label": "Remove", "total_label": "Total"}},
                }],
            }],
        }],
    }


def page_with(tree):
    return MagicMock(slug="home", titles={"en": "Home"}, published_tree=tree)


def cart_row(items):
    return MagicMock(items=items)


def ok_script(tree=None, cart=None, **row_kw):
    """bypass on, activation, bypass off, bind, page (same shape as
    test_public_pages.ok_script), then the cart select when one happens."""
    out = [None, activation_row(**row_kw), None, None, page_with(tree or cart_tree())]
    if cart is not ...:
        out.append(cart)
    return out


def price(amount, currency="EGP"):
    return {"schema": "mizan.money.experimental.v0", "amount": amount, "currency": currency}


class PublicCartPageTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        pp._rate_hits.clear()
        self._saved_host = settings.PUBLIC_SITE_HOST
        settings.PUBLIC_SITE_HOST = HOST
        # The cart's link on to checkout looks up the site's checkout page; these tests
        # script every other read, so that lookup answers "none" here (its own tests are
        # in test_public_shop_links.py).
        lookup = patch.object(pp, "_function_page_path", new=AsyncMock(return_value=None))
        lookup.start()
        self.addCleanup(lookup.stop)
        stock = patch('app.activities.general.modules.inventory.storefront.stock.stock_state', new=AsyncMock(return_value=(None, False)))
        stock.start()
        self.addCleanup(stock.stop)

    def tearDown(self):
        settings.PUBLIC_SITE_HOST = self._saved_host

    async def test_live_cart_renders_repriced_lines_and_forms(self):
        items = [{"p": PRODUCT_A, "q": 2}, {"p": PRODUCT_B, "q": 1}]
        db = db_scripted(ok_script(cart=cart_row(items)))
        reader = AsyncMock(side_effect=[
            {"name": "Lens", "price": price("12.50"), "image": None, "description": None},
            {"name": "Strap", "price": price("5.00"), "image": None, "description": None},
        ])
        with patch(_MODULES, new=AsyncMock(return_value=[])), patch(_CARDS, new=reader):
            res = await pp.public_page("site", "home", make_request(cookie=TOKEN), db)
        html = res.body.decode()
        self.assertEqual(res.status_code, 200)
        self.assertIn("Lens", html)
        self.assertIn("25 EGP", html)   # 12.50 x 2, server-computed
        self.assertIn("5 EGP", html)
        self.assertIn("30 EGP", html)   # the grand total
        self.assertEqual(html.count('action="/cart/site/home/set?lang=en"'), 4)
        self.assertIn(f'value="{PRODUCT_A}"', html)
        self.assertNotIn("Your cart is empty.", html)

    async def test_unexposable_or_unpriced_lines_are_listed_as_not_available(self):
        items = [{"p": PRODUCT_A, "q": 2}, {"p": PRODUCT_B, "q": 1}, {"p": PRODUCT_B, "q": 3}]
        db = db_scripted(ok_script(cart=cart_row(items)))
        reader = AsyncMock(side_effect=[
            {"name": "Lens", "price": price("12.50"), "image": None, "description": None},
            None,  # unexposable
            {"name": "NoPrice", "price": None, "image": None, "description": None},
        ])
        names = AsyncMock(return_value={PRODUCT_B: "Hidden"})
        with patch(_MODULES, new=AsyncMock(return_value=[])), patch(_CARDS, new=reader), \
                patch('app.activities.general.modules.inventory.storefront.cards.names_for_cart', new=names):
            res = await pp.public_page("site", "home", make_request(cookie=TOKEN), db)
        html = res.body.decode()
        self.assertIn("Lens", html)
        self.assertIn("Not available now · No longer in the shop", html)
        self.assertIn("Not available now · Has no price right now", html)
        self.assertEqual(names.await_args.args[-1], [PRODUCT_B])
        self.assertIn('<span class="mz-cart-grand">25 EGP</span>', html)  # the total leaves them out
        self.assertEqual(html.count('<form class="mz-cart-rmform"'), 3)

    async def test_no_cookie_renders_empty_state_without_cart_read(self):
        db = db_scripted(ok_script())
        with patch(_MODULES, new=AsyncMock(return_value=[])), patch(_CARDS, new=AsyncMock()):
            res = await pp.public_page("site", "home", make_request(), db)
        html = res.body.decode()
        self.assertEqual(res.status_code, 200)
        self.assertIn("Your cart is empty.", html)
        self.assertEqual(db.execute.await_count, 5)  # activation x3 + bind + page only

    async def test_malformed_cookie_renders_empty_state_without_cart_read(self):
        db = db_scripted(ok_script())
        with patch(_MODULES, new=AsyncMock(return_value=[])), patch(_CARDS, new=AsyncMock()):
            res = await pp.public_page("site", "home", make_request(cookie="bad token!"), db)
        self.assertIn("Your cart is empty.", res.body.decode())
        self.assertEqual(db.execute.await_count, 5)

    async def test_synthetic_scope_renders_empty_state_without_cart_read(self):
        db = db_scripted(ok_script(allow_data=False))
        with patch(_MODULES, new=AsyncMock(return_value=[])), patch(_CARDS, new=AsyncMock()):
            res = await pp.public_page("site", "home", make_request(cookie=TOKEN), db)
        self.assertIn("Your cart is empty.", res.body.decode())
        self.assertEqual(db.execute.await_count, 5)

    async def test_mixed_currencies_never_merge_into_one_total(self):
        items = [{"p": PRODUCT_A, "q": 1}, {"p": PRODUCT_B, "q": 1}]
        db = db_scripted(ok_script(cart=cart_row(items)))
        reader = AsyncMock(side_effect=[
            {"name": "Lens", "price": price("12.50", "EGP"), "image": None, "description": None},
            {"name": "Book", "price": price("5.00", "USD"), "image": None, "description": None},
        ])
        with patch(_MODULES, new=AsyncMock(return_value=[])), patch(_CARDS, new=reader):
            res = await pp.public_page("site", "home", make_request(cookie=TOKEN), db)
        html = res.body.decode()
        self.assertIn("Lens", html)
        self.assertIn("Not available now", html)
        self.assertIn("12.50 EGP", html)
        self.assertNotIn("USD", html)


if __name__ == "__main__":
    unittest.main()
