"""The shopping path's own links on the public site (acceptance rerun, 22 Dec 2026).

- A visitor on /cart could not reach checkout unless the owner had added a button by hand. The
  cart block now leads on to the site's published checkout page whenever the cart has
  something in it, site-prefixed and in the visitor's language.
- An accepted add came back to the product page with no word about it. The page now confirms
  it beside the add button that was pressed, with a link to the cart, and with no JavaScript.
- An old product address answered 404 once the product was given an address of its own. It
  now moves (301) to the address the product answers on, keeping ?lang=.

DB is scripted like test_public_cart_page.py.
"""
import os
import sys
import types
import unittest
import uuid
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
os.environ.setdefault('PUBLIC_SITE_HOST', 'mizan-studio-feature-test.vercel.app')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'system' / 'core' / 'backend'))

from app.core.config import settings  # noqa: E402
from website_api.routers import public_pages as pp  # noqa: E402

TID = uuid.UUID("a1b975ac-32ac-4813-9b35-e43069616c5f")
HOST = "mizan-studio-feature-test.vercel.app"
PRODUCT = "b2c975ac-32ac-4813-9b35-e43069616c5f"
OTHER = "c3d186ce-54ce-4035-b756-e64189827e71"
TOKEN = "a" * 43
_CARDS = 'app.activities.general.modules.inventory.storefront.cards.read_route_item'
_MODULES = 'website_api.routers.public_pages.get_active_modules'


def make_request(query=None, cookie=None):
    return types.SimpleNamespace(headers={"host": HOST}, client=types.SimpleNamespace(host="203.0.113.10"),
                                 query_params=query or {}, cookies={"mizan_cart": cookie} if cookie else {},
                                 method="GET")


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


def tree(*blocks):
    return {"id": "n_r000", "type": "section", "settings": {}, "content": {}, "children": [{
        "id": "n_c000", "type": "columns", "settings": {}, "content": {}, "children": [{
            "id": "n_c100", "type": "column", "settings": {}, "content": {}, "children": list(blocks)}]}]}


CART = {"id": "n_cart", "type": "cart", "settings": {"desktop": {}},
        "content": {"ar": {"total_label": "الإجمالي"}, "en": {"total_label": "Total"}}}


def add_button(product):
    return {"id": "n_add" + product[:4], "type": "add_to_cart", "settings": {"desktop": {}},
            "content": {"ar": {"label": "أضف للسلة", "product": product},
                        "en": {"label": "Add to cart", "product": product}}}


def script(page_tree, *extra, slug="home"):
    """bypass on, activation, bypass off, bind, page; then whatever the page reads."""
    page = MagicMock(slug=slug, titles={"ar": "الصفحة", "en": "Page"}, published_tree=page_tree, home_slug="home")
    row = MagicMock(tid=TID, tstatus="active", allow_data=True, activation_theme={})
    return [None, row, None, None, page, *extra]


def price(amount):
    return {"schema": "mizan.money.experimental.v0", "amount": amount, "currency": "EGP"}


def body(html):
    assert "<body>" in html, html[:300]
    return html.split("<body>", 1)[1]


class _Base(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        pp._rate_hits.clear()
        self._saved_host = settings.PUBLIC_SITE_HOST
        settings.PUBLIC_SITE_HOST = HOST

    def tearDown(self):
        settings.PUBLIC_SITE_HOST = self._saved_host


class TheCartLeadsOnToCheckout(_Base):
    async def render_cart(self, lookup, lang=None, items=({"p": PRODUCT, "q": 1},), page_path="cart"):
        db = db_scripted(script(tree(CART), MagicMock(items=list(items)), slug=page_path))
        reader = AsyncMock(return_value={"name": "Mouse", "price": price("265.00"), "image": None})
        with patch(_MODULES, new=AsyncMock(return_value=[])), patch(_CARDS, new=reader), \
                patch('app.activities.general.modules.inventory.storefront.stock.stock_state', new=AsyncMock(return_value=(None, False))), \
                patch.object(pp, "_function_page_path", new=lookup):
            res = await pp.public_page("site", page_path,
                                       make_request({"lang": lang} if lang else {}, cookie=TOKEN), db)
        self.assertEqual(res.status_code, 200)
        return body(res.body.decode())

    async def test_a_cart_with_something_in_it_links_to_the_checkout_page(self):
        lookup = AsyncMock(return_value="/checkout")
        html = await self.render_cart(lookup)
        self.assertIn('<a class="mz-button mz-button-primary mz-cart-checkout" href="/site/site/checkout">'
                      'متابعة إتمام الطلب</a>', html)
        self.assertEqual(lookup.await_args.args[1:], (HOST, "site", TID, "checkout"))

    async def test_the_link_keeps_the_visitors_language(self):
        html = await self.render_cart(AsyncMock(return_value="/checkout"), lang="en")
        self.assertIn('href="/site/site/checkout?lang=en">Proceed to checkout</a>', html)

    async def test_no_link_without_a_published_checkout_page(self):
        html = await self.render_cart(AsyncMock(return_value=None))
        self.assertNotIn("mz-cart-checkout", html)

    async def test_no_link_on_an_empty_cart(self):
        html = await self.render_cart(AsyncMock(return_value="/checkout"), items=())
        self.assertNotIn("mz-cart-checkout", html)
        self.assertIn("السلة فارغة.", html)

    async def test_no_link_when_the_checkout_is_on_the_cart_page_itself(self):
        html = await self.render_cart(AsyncMock(return_value="/cart"))
        self.assertNotIn("mz-cart-checkout", html)


class AnAcceptedAddSaysSo(_Base):
    async def render(self, query, lookup):
        # The last answer: which of its products need a prescription.
        db = db_scripted(script(tree(add_button(PRODUCT), add_button(OTHER)), None, slug="shop"))
        with patch(_MODULES, new=AsyncMock(return_value=[])), \
                patch.object(pp, "_function_page_path", new=lookup):
            res = await pp.public_page("site", "shop", make_request(query), db)
        self.assertEqual(res.status_code, 200)
        return body(res.body.decode())

    async def test_the_added_product_is_confirmed_once_with_a_link_to_the_cart(self):
        lookup = AsyncMock(return_value="/cart")
        html = await self.render({"cart_added": PRODUCT}, lookup)
        notice = ('<p class="mz-form-success mz-addcart-added" role="status">تمت الإضافة إلى السلة.'
                  ' <a class="mz-addcart-viewcart" href="/site/site/cart">عرض السلة</a></p>')
        self.assertEqual(html.count(notice), 1)
        # It sits right before the button that was pressed, not the other product's.
        self.assertLess(html.index(notice), html.index(f'value="{PRODUCT}"'))
        self.assertGreater(html.index(notice), html.index("n_add" + PRODUCT[:4]))
        self.assertEqual(lookup.await_args.args[1:], (HOST, "site", TID, "cart"))

    async def test_in_english_it_keeps_the_language(self):
        html = await self.render({"cart_added": PRODUCT, "lang": "en"}, AsyncMock(return_value="/cart"))
        self.assertIn('Added to your cart. <a class="mz-addcart-viewcart" href="/site/site/cart?lang=en">View cart</a>',
                      html)

    async def test_without_a_cart_page_it_still_says_so(self):
        html = await self.render({"cart_added": PRODUCT}, AsyncMock(return_value=None))
        self.assertIn("تمت الإضافة إلى السلة.</p>", html)
        self.assertNotIn("mz-addcart-viewcart", html)

    async def test_anything_but_a_product_id_is_ignored(self):
        lookup = AsyncMock(return_value="/cart")
        for junk in ("<script>", "1", PRODUCT + "x", ""):
            pp._rate_hits.clear()
            html = await self.render({"cart_added": junk}, lookup)
            self.assertNotIn("mz-addcart-added", html)
            self.assertNotIn("<script>", html)
        lookup.assert_not_awaited()

    async def test_a_plain_visit_reads_no_cart_page(self):
        lookup = AsyncMock(return_value="/cart")
        html = await self.render({}, lookup)
        self.assertNotIn("mz-addcart-added", html)
        lookup.assert_not_awaited()


class TheFunctionPageLookup(unittest.IsolatedAsyncioTestCase):
    async def test_the_first_published_and_enabled_page_wins(self):
        db = AsyncMock()
        rows = MagicMock()
        rows.scalars.return_value.all.return_value = ["checkout", "pay"]
        db.execute.return_value = rows
        with patch.object(pp, "_activation", new=AsyncMock(side_effect=[None, MagicMock()])) as activation:
            path = await pp._function_page_path(db, HOST, "site", TID, "checkout")
        self.assertEqual(path, "/pay")
        self.assertEqual([c.args[1:] for c in activation.await_args_list], [(HOST, "site", "checkout"), (HOST, "site", "pay")])
        sql, params = str(db.execute.await_args.args[0]), db.execute.await_args.args[1]
        self.assertIn("tenant_id = :t", sql)
        self.assertIn("status = 'published'", sql)
        self.assertEqual(params["t"], TID)
        self.assertEqual(params["path"], '$.** ? (@.type == "checkout")')
        self.assertEqual(params["prefer"], "checkout")

    async def test_none_when_no_page_is_open_to_visitors(self):
        db = AsyncMock()
        rows = MagicMock()
        rows.scalars.return_value.all.return_value = ["cart"]
        db.execute.return_value = rows
        with patch.object(pp, "_activation", new=AsyncMock(return_value=None)):
            self.assertIsNone(await pp._function_page_path(db, HOST, "site", TID, "cart"))


class AnOldProductAddressMoves(_Base):
    async def visit(self, address, moved, lang=None):
        db = db_scripted(script({"id": "n_r", "type": "section"}, slug="product"))
        with patch.object(pp, "_route_item_by_slug", new=AsyncMock(return_value=None)), \
                patch.object(pp, "_moved_product_slug", new=AsyncMock(return_value=moved)) as lookup, \
                patch.object(pp, "_product_notice_links", new=AsyncMock(return_value=[])):
            res = await pp.public_product("site", address, make_request({"lang": lang} if lang else {}), db)
        return res, lookup

    async def test_the_arabic_name_address_moves_to_the_english_one(self):
        res, lookup = await self.visit("ماوس-لوجيتك-b100-سلك", "logitech-b100-wired-mouse")
        self.assertEqual(res.status_code, 301)
        self.assertEqual(res.headers["location"], "/site/site/product/logitech-b100-wired-mouse")
        self.assertEqual(lookup.await_args.args[1:], (TID, "ماوس-لوجيتك-b100-سلك"))

    async def test_the_language_travels(self):
        res, _ = await self.visit("old-mouse", "logitech-b100-wired-mouse", lang="en")
        self.assertEqual(res.headers["location"], "/site/site/product/logitech-b100-wired-mouse?lang=en")

    async def test_a_language_that_is_not_one_is_dropped(self):
        res, _ = await self.visit("old-mouse", "logitech-b100-wired-mouse", lang="en\r\nx")
        self.assertEqual(res.headers["location"], "/site/site/product/logitech-b100-wired-mouse")

    async def test_an_address_nothing_ever_answered_on_is_still_the_notice(self):
        res, _ = await self.visit("nope", None)
        self.assertEqual(res.status_code, 404)
        self.assertIn("المنتج ده مش متاح دلوقتي", res.body.decode())


if __name__ == "__main__":
    unittest.main()


class TheFilterAddressIsTidied(_Base):
    """sf2 trial: ticking one brand landed on "?q=&brand=…&min=&max=". The empty fields a GET
    filter form sends are dropped with one redirect; everything else is kept as it was."""

    def request(self, query, path="/site/site/shop"):
        req = make_request()
        req.url = types.SimpleNamespace(query=query, path=path)
        return req

    def test_only_empty_listing_fields_and_page_one_go(self):
        tidy = pp._tidy_query
        self.assertEqual(tidy(self.request("q=&brand=logitech&min=&max=&sort=price_asc")), "brand=logitech&sort=price_asc")
        self.assertEqual(tidy(self.request("q=&min=&max=&p=1&lang=en")), "lang=en")
        self.assertEqual(tidy(self.request("q=&min=")), "")
        self.assertIsNone(tidy(self.request("brand=logitech&lang=en")))
        self.assertIsNone(tidy(self.request("")))
        self.assertIsNone(tidy(self.request("form_sent=&brand=hp")))   # not a listing field: kept

    def test_the_default_order_leaves_the_address(self):
        # sf3 trial: the phone filter sheet sends its sort box, so ticking one brand there landed
        # on "?sort=new&brand=logitech" while the desktop's filter form gave "?brand=logitech".
        tidy = pp._tidy_query
        self.assertEqual(tidy(self.request("sort=new&brand=logitech")), "brand=logitech")
        self.assertEqual(tidy(self.request("q=&sort=&brand=hp")), "brand=hp")
        self.assertIsNone(tidy(self.request("sort=price_desc&brand=hp")))

    async def test_the_page_redirects_to_the_tidy_address_before_reading_anything(self):
        db = AsyncMock()
        with patch.object(pp, "_activation", new=AsyncMock()) as activation:
            res = await pp.public_page("site", "shop", self.request("q=&brand=hp&cat=%D9%85&max="), db)
        self.assertEqual(res.status_code, 302)
        self.assertEqual(res.headers["location"], "/site/site/shop?brand=hp&cat=%D9%85")
        activation.assert_not_awaited()
