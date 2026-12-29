"""The storefront stock guard on the visitor routes.

A tracked product used to accept any quantity on add and the checkout created
the order anyway, so the shop sold past zero in silence. Pinned here: an add
or a checkout whose quantity is above the balance is refused with the reason
code the page renders as a notice, nothing is written, and the cart stays open;
a product allowed to backorder and a product that is not stock-counted are
never refused. The arithmetic and the flag are pinned in
system/core/backend/tests/test_stock_guard_rules.py; DB is mocked like
test_public_cart.py, with the stock read itself patched so the balance is an
explicit number.
"""
import json
import os
import sys
import types
import unittest
import uuid
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
os.environ.setdefault('PUBLIC_SITE_HOST', 'sites.example')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'system' / 'core' / 'backend'))

from website_api import ratelimit
from website_api.routers import public_cart as pc
from website_api.routers import public_pages as pp

TID = uuid.UUID("a1b975ac-32ac-4813-9b35-e43069616c5f")
HOST = "sites.example"
PRODUCT = "b2c975ac-32ac-4813-9b35-e43069616c5f"
PRODUCT_B = "c3d186ce-54ce-6035-b756-e64189827e71"
TOKEN = "a" * 43

_CARDS = 'app.activities.general.modules.inventory.storefront.cards.read_route_item'
_MODULES = 'website_api.routers.public_cart.get_active_modules'
_STOCK = 'app.activities.general.modules.inventory.storefront.stock.stock_state'
_MODELS = 'app.activities.general.modules.storefront.models'


class FakeForm(dict):
    def multi_items(self):
        return list(self._items)


def make_form(pairs):
    form = FakeForm(pairs)
    form._items = list(pairs)
    return form


def make_request(host=HOST, ip="203.0.113.10", form=None, query=None, cookie=None):
    async def _form():
        return form if form is not None else make_form([])

    async def _stream():
        yield b""

    headers = {"host": host, "origin": f"https://{host}"}
    cookies = {pc._CART_COOKIE: cookie} if cookie else {}
    return types.SimpleNamespace(headers=headers, client=types.SimpleNamespace(host=ip),
                                 query_params=query or {}, form=_form,
                                 stream=lambda: _stream(), cookies=cookies)


def db_scripted(results):
    db = AsyncMock()
    items = iter(results)
    db.executed = []

    async def _exec(stmt, params=None):
        db.executed.append((str(stmt), params))
        nxt = next(items)
        r = MagicMock()
        if isinstance(nxt, tuple) and nxt and nxt[0] == "rc":
            r.rowcount = nxt[1]
            r.first.return_value = None
        else:
            r.rowcount = 1
            r.first.return_value = nxt
        return r

    db.execute.side_effect = _exec
    db.connection.return_value = AsyncMock()
    return db


def activation_row():
    return MagicMock(tid=TID, tstatus="active", allow_data=False, activation_theme={})


def cart_row(items, status="open", order_number=None):
    return MagicMock(id=uuid.uuid4(), items=items, status=status, order_number=order_number)


def add_script(cart=...):
    """Bypass on, activation, bypass off, bind, then the cart select if any."""
    out = [None, activation_row(), None, None]
    if cart is not ...:
        out.append(cart)
    return out


def checkout_script(cart):
    """The add script plus the conditional claim update."""
    return add_script(cart) + [("rc", 1)]


GOOD_ADD = make_form([("product", PRODUCT), ("website", "")])
GOOD_FORM = make_form([("name", "Ammar"), ("phone", "01001234567"),
                       ("address", "1 Main St"), ("notes", ""), ("website", "")])


class FakeOrder:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)
        self.items = []


class FakeItem:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)


def price(amount, currency="EGP"):
    return {"schema": "mizan.money.experimental.v0", "amount": amount, "currency": currency}


def stock(value, backorder=False):
    return patch(_STOCK, new=AsyncMock(return_value=(value, backorder)))


class StockGuardAddTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        def no_db():
            raise ConnectionRefusedError("offline test")
        counter = patch.object(ratelimit, "_open_session", no_db)
        counter.start()
        self.addCleanup(counter.stop)
        ratelimit._degraded = True
        self.addCleanup(setattr, ratelimit, "_degraded", False)
        pc._cart_hits.clear()
        self._saved_host = pp.settings.PUBLIC_SITE_HOST
        pp.settings.PUBLIC_SITE_HOST = HOST

    def tearDown(self):
        pp.settings.PUBLIC_SITE_HOST = self._saved_host

    def patches(self, available=None, backorder=False, item=None):
        return (patch(_MODULES, new=AsyncMock(return_value=[])),
                patch(_CARDS, new=AsyncMock(return_value=item or {"name": "Lens"})),
                stock(available, backorder))

    async def test_an_add_above_the_balance_is_refused_and_stores_nothing(self):
        db = db_scripted(add_script())  # no cart write row: any write would run dry
        p1, p2, p3 = self.patches(available=0)
        with p1, p2, p3:
            res = await pc.cart_add("site", "shop", make_request(form=GOOD_ADD), db)
        self.assertEqual(res.status_code, 303)
        self.assertEqual(res.headers["location"], "/site/site/shop?cart_error=stock")
        self.assertNotIn("set-cookie", res.headers)
        db.commit.assert_not_awaited()

    async def test_a_product_with_no_price_is_not_added(self):
        db = db_scripted(add_script())
        p1, p2, p3 = self.patches(available=5, item={"name": "Lens", "priced": False})
        with p1, p2, p3:
            res = await pc.cart_add("site", "shop", make_request(form=GOOD_ADD), db)
        self.assertEqual(res.headers["location"], "/site/site/shop?cart_error=price")
        db.commit.assert_not_awaited()

    async def test_the_runtime_gets_the_count_or_the_reason(self):
        asks = make_request(form=GOOD_ADD)
        asks.headers["accept"] = "application/json"
        p1, p2, p3 = self.patches(available=3)
        with p1, p2, p3:
            res = await pc.cart_add("site", "shop", asks, db_scripted(add_script() + [None]))
        self.assertEqual((res.status_code, json.loads(res.body)), (200, {"count": 1}))
        self.assertIn(pc._CART_COOKIE, res.headers["set-cookie"])
        p1, p2, p3 = self.patches(available=0)
        with p1, p2, p3:
            res = await pc.cart_add("site", "shop", asks, db_scripted(add_script()))
        self.assertEqual((res.status_code, json.loads(res.body)), (409, {"error": "stock"}))
        self.assertNotIn("set-cookie", res.headers)

    async def test_the_refusal_carries_the_language_back(self):
        db = db_scripted(add_script())
        p1, p2, p3 = self.patches(available=0)
        with p1, p2, p3:
            res = await pc.cart_add("site", "shop",
                                    make_request(form=GOOD_ADD, query={"lang": "ar"}), db)
        self.assertEqual(res.headers["location"], "/site/site/shop?cart_error=stock&lang=ar")

    async def test_an_add_within_the_balance_is_accepted(self):
        db = db_scripted(add_script() + [None])  # +INSERT
        p1, p2, p3 = self.patches(available=3)
        with p1, p2, p3:
            res = await pc.cart_add("site", "shop", make_request(form=GOOD_ADD), db)
        self.assertEqual(res.status_code, 303)
        self.assertEqual(res.headers["location"], f"/site/site/shop?cart_added={PRODUCT}")
        self.assertIn("set-cookie", res.headers)
        db.commit.assert_awaited()

    async def test_the_whole_cart_line_is_what_is_measured_not_the_increment(self):
        # Two already in the cart, one more added: the guard judges three.
        db = db_scripted(add_script(cart_row([{"p": PRODUCT, "q": 2}])) + [None])
        p1, p2, p3 = self.patches(available=2)
        with p1, p2, p3:
            res = await pc.cart_add("site", "shop", make_request(form=GOOD_ADD, cookie=TOKEN), db)
        self.assertEqual(res.headers["location"], "/site/site/shop?cart_error=stock")
        db.commit.assert_not_awaited()

    async def test_a_set_above_the_balance_is_refused(self):
        db = db_scripted(add_script(cart_row([{"p": PRODUCT, "q": 1}])))
        form = make_form([("product", PRODUCT), ("qty", "4"), ("website", "")])
        p1, p2, p3 = self.patches(available=2)
        with p1, p2, p3:
            res = await pc.cart_set("site", "shop", make_request(form=form, cookie=TOKEN), db)
        self.assertEqual(res.headers["location"], "/site/site/shop?cart_error=cart_stock")
        db.commit.assert_not_awaited()

    async def test_removing_a_line_is_never_refused(self):
        # qty 0 is a removal: it must work even for a product at zero.
        db = db_scripted(add_script(cart_row([{"p": PRODUCT, "q": 1}])) + [None])
        form = make_form([("product", PRODUCT), ("qty", "0"), ("website", "")])
        p1, p2, p3 = self.patches(available=0)
        with p1, p2, p3:
            res = await pc.cart_set("site", "shop", make_request(form=form, cookie=TOKEN), db)
        self.assertEqual(res.headers["location"], "/site/site/shop")
        db.commit.assert_awaited()

    async def test_a_backorder_product_may_be_oversold(self):
        db = db_scripted(add_script() + [None])
        p1, p2, p3 = self.patches(available=0, backorder=True)
        with p1, p2, p3:
            res = await pc.cart_add("site", "shop", make_request(form=GOOD_ADD), db)
        self.assertEqual(res.headers["location"], f"/site/site/shop?cart_added={PRODUCT}")
        db.commit.assert_awaited()

    async def test_an_untracked_product_is_never_refused(self):
        db = db_scripted(add_script() + [None])
        p1, p2, p3 = self.patches(available=None)
        with p1, p2, p3:
            res = await pc.cart_add("site", "shop", make_request(form=GOOD_ADD), db)
        self.assertEqual(res.headers["location"], f"/site/site/shop?cart_added={PRODUCT}")
        db.commit.assert_awaited()

    async def test_an_unexposable_product_still_gets_the_plain_redirect(self):
        # The stock read must not turn the no-oracle answer into a different one.
        db = db_scripted(add_script())
        p1 = patch(_MODULES, new=AsyncMock(return_value=[]))
        p2 = patch(_CARDS, new=AsyncMock(return_value=None))
        p3 = stock(0)
        with p1, p2, p3:
            res = await pc.cart_add("site", "shop", make_request(form=GOOD_ADD), db)
        self.assertEqual(res.headers["location"], "/site/site/shop")


class StockGuardRefusalAddressTests(unittest.IsolatedAsyncioTestCase):
    """A refused add goes back to the product the shopper was looking at.

    The bare template address (/site/<slug>/product) has no record behind it, so
    the shopper landed on an empty product card with an error under it - which
    reads as a broken shop, not a refusal. The redirect carries the product's own
    canonical address, and a slug that cannot be resolved falls back to the plain
    page rather than turning the refusal into an error.
    """

    def setUp(self):
        def no_db():
            raise ConnectionRefusedError("offline test")
        counter = patch.object(ratelimit, "_open_session", no_db)
        counter.start()
        self.addCleanup(counter.stop)
        ratelimit._degraded = True
        self.addCleanup(setattr, ratelimit, "_degraded", False)
        pc._cart_hits.clear()
        self._saved_host = pp.settings.PUBLIC_SITE_HOST
        pp.settings.PUBLIC_SITE_HOST = HOST

    def tearDown(self):
        pp.settings.PUBLIC_SITE_HOST = self._saved_host

    def patches(self, slug_result=None, slug_error=None):
        def resolve(_db):
            if slug_error is not None:
                async def boom(_ctx, _item):
                    raise slug_error
                return boom
            async def found(_ctx, _item):
                return slug_result
            return found
        return (patch(_MODULES, new=AsyncMock(return_value=[])),
                patch(_CARDS, new=AsyncMock(return_value={"name": "Lens"})),
                stock(0),
                patch("app.platform.site.storefront.registry.public_slug_for_item",
                      new=MagicMock(side_effect=resolve)))

    async def test_a_refused_add_returns_to_the_product_page(self):
        db = db_scripted(add_script())
        p1, p2, p3, p4 = self.patches(slug_result="lens-50mm")
        with p1, p2, p3, p4:
            res = await pc.cart_add("site", "product", make_request(form=GOOD_ADD), db)
        self.assertEqual(res.status_code, 303)
        self.assertEqual(res.headers["location"],
                         "/site/site/product/lens-50mm?cart_error=stock")

    async def test_the_product_address_keeps_the_language(self):
        db = db_scripted(add_script())
        p1, p2, p3, p4 = self.patches(slug_result="lens-50mm")
        with p1, p2, p3, p4:
            res = await pc.cart_add("site", "product",
                                    make_request(form=GOOD_ADD, query={"lang": "ar"}), db)
        self.assertEqual(res.headers["location"],
                         "/site/site/product/lens-50mm?cart_error=stock&lang=ar")

    async def test_an_unresolvable_slug_falls_back_to_the_plain_page(self):
        # The refusal must never become an error because the address nicety failed.
        db = db_scripted(add_script())
        p1, p2, p3, p4 = self.patches(slug_error=RuntimeError("no slug"))
        with p1, p2, p3, p4:
            res = await pc.cart_add("site", "product", make_request(form=GOOD_ADD), db)
        self.assertEqual(res.status_code, 303)
        self.assertEqual(res.headers["location"], "/site/site/product?cart_error=stock")

    async def test_a_listing_page_refusal_stays_on_the_listing(self):
        db = db_scripted(add_script())
        p1, p2, p3, p4 = self.patches(slug_result="lens-50mm")
        with p1, p2, p3, p4:
            res = await pc.cart_add("site", "shop", make_request(form=GOOD_ADD), db)
        self.assertEqual(res.headers["location"], "/site/site/shop?cart_error=stock")


class StockGuardCheckoutTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        def no_db():
            raise ConnectionRefusedError("offline test")
        counter = patch.object(ratelimit, "_open_session", no_db)
        counter.start()
        self.addCleanup(counter.stop)
        ratelimit._degraded = True
        self.addCleanup(setattr, ratelimit, "_degraded", False)
        # The order's code (E1-01) is pinned against the database in system/erp/backend/tests.
        codes = patch("app.activities.general.modules.storefront.service.next_order_code",
                      new=AsyncMock(return_value="ORD-2612-0001"))
        codes.start()
        self.addCleanup(codes.stop)
        pc._cart_hits.clear()
        pc._checkout_hits.clear()
        self._saved_host = pp.settings.PUBLIC_SITE_HOST
        pp.settings.PUBLIC_SITE_HOST = HOST

    def tearDown(self):
        pp.settings.PUBLIC_SITE_HOST = self._saved_host

    def patches(self, available=None, backorder=False, amount="12.50"):
        return (patch(_MODULES, new=AsyncMock(return_value=[])),
                patch(_CARDS, new=AsyncMock(return_value={"name": "Lens", "price": price(amount)})),
                patch(f"{_MODELS}.StorefrontOrder", FakeOrder),
                patch(f"{_MODELS}.StorefrontOrderItem", FakeItem),
                stock(available, backorder))

    async def test_a_checkout_above_the_balance_is_refused_before_anything_is_written(self):
        db = db_scripted(checkout_script(cart_row([{"p": PRODUCT, "q": 2}])))
        p1, p2, p3, p4, p5 = self.patches(available=1)
        with p1, p2, p3, p4, p5:
            res = await pc.cart_checkout("site", "home", make_request(form=GOOD_FORM, cookie=TOKEN), db)
        self.assertEqual(res.status_code, 303)
        self.assertEqual(res.headers["location"], "/site/site/home?cart_error=checkout_items")
        # The claim is rolled back, so the cart stays open and nothing is created.
        db.rollback.assert_awaited()
        db.commit.assert_not_awaited()
        self.assertFalse(any("site_carts SET order_number" in stmt for stmt, _ in db.executed))

    async def test_a_checkout_the_stock_covers_is_placed(self):
        db = db_scripted(checkout_script(cart_row([{"p": PRODUCT, "q": 2}])) + [("rc", 1)])
        p1, p2, p3, p4, p5 = self.patches(available=2)
        with p1, p2, p3, p4, p5:
            res = await pc.cart_checkout("site", "home", make_request(form=GOOD_FORM, cookie=TOKEN), db)
        self.assertEqual(res.status_code, 303)
        self.assertIn("ordered=ORD-", res.headers["location"])
        db.commit.assert_awaited()
        db.rollback.assert_not_awaited()

    async def test_the_order_line_keeps_the_shopper_language(self):
        # An Arabic shop used to record the product's English name on the order
        # line, because the checkout read the record with "en" pinned. The line is
        # what the merchant reads back in the ERP, so it has to be the name the
        # shopper bought from.
        db = db_scripted(checkout_script(cart_row([{"p": PRODUCT, "q": 1}])) + [("rc", 1)])
        seen = []

        async def reader(_db, ctx, item_key, fields):
            seen.append(ctx.language)
            return {"name": "بروسيسور", "price": price("12.50")}

        p1 = patch(_MODULES, new=AsyncMock(return_value=[]))
        p2 = patch(_CARDS, new=reader)
        p3 = patch(f"{_MODELS}.StorefrontOrder", FakeOrder)
        p4 = patch(f"{_MODELS}.StorefrontOrderItem", FakeItem)
        p5 = stock(1)
        with p1, p2, p3, p4, p5:
            res = await pc.cart_checkout("site", "home",
                                         make_request(form=GOOD_FORM, cookie=TOKEN,
                                                      query={"lang": "ar"}), db)
        self.assertEqual(seen, ["ar"])
        self.assertIn("ordered=ORD-", res.headers["location"])

    async def test_a_backorder_product_does_not_block_the_checkout(self):
        db = db_scripted(checkout_script(cart_row([{"p": PRODUCT, "q": 5}])) + [("rc", 1)])
        p1, p2, p3, p4, p5 = self.patches(available=0, backorder=True)
        with p1, p2, p3, p4, p5:
            res = await pc.cart_checkout("site", "home", make_request(form=GOOD_FORM, cookie=TOKEN), db)
        self.assertIn("ordered=ORD-", res.headers["location"])
        db.commit.assert_awaited()


if __name__ == "__main__":
    unittest.main()
