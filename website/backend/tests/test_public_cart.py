"""Visitor cart mutations: POST /cart/{slug}/{page}/(add|set).

Pins: host/slug strictly validated (404, no DB read); Origin allowlist;
honeypot answers a fake success and stores nothing; duplicated or unknown
keys, missing product, malformed uuid and bad quantities are 400; a product
that is not exposable through the consent-checked route reader gets the same
303 as a real mutation and stores nothing (no oracle); a successful add
creates the cart row server-side and answers 303 with the opaque HttpOnly
cookie; existing carts update in place; the per-(IP, host, slug) fixed
window rate limit answers over-limit posts 429.
DB is mocked like test_public_forms.py.
"""
import types
import unittest
import uuid
from unittest.mock import AsyncMock, MagicMock, patch

from .blind_at_commit import BlindAtCommit

import os, sys
from pathlib import Path
os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
os.environ.setdefault('PUBLIC_SITE_HOST', 'sites.example')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'system' / 'core' / 'backend'))

from app.framework.storefront_runtime import SourceUnavailable
from website_api import ratelimit
from website_api.routers import public_cart as pc
from website_api.routers import public_pages as pp

TID = uuid.UUID("a1b975ac-32ac-4813-9b35-e43069616c5f")
HOST = "sites.example"
PRODUCT = "b2c975ac-32ac-4813-9b35-e43069616c5f"
TOKEN = "a" * 43

_SLUG = 'app.platform.site.storefront.registry.public_slug_for_item'
_CARDS = 'app.activities.general.modules.inventory.storefront.cards.read_route_item'
_MODULES = 'website_api.routers.public_cart.get_active_modules'


class FakeForm(dict):
    def multi_items(self):
        return list(self._items)


def make_form(pairs):
    form = FakeForm(pairs)
    form._items = list(pairs)
    return form


def make_request(host=HOST, ip="203.0.113.10", form=None, query=None, origin="default",
                 content_length=None, body_chunks=(), cookie=None):
    async def _form():
        return form if form is not None else make_form([])

    async def _stream():
        for chunk in body_chunks:
            yield chunk

    headers = {"host": host}
    if origin == "default":
        headers["origin"] = f"https://{host}"
    elif origin is not None:
        headers["origin"] = origin
    if content_length is not None:
        headers["content-length"] = content_length
    cookies = {pc._CART_COOKIE: cookie} if cookie else {}
    return types.SimpleNamespace(headers=headers, client=types.SimpleNamespace(host=ip),
                                 query_params=query or {}, form=_form,
                                 stream=lambda: _stream(), cookies=cookies)


def db_scripted(results):
    db = AsyncMock()
    items = iter(results)

    async def _exec(stmt, params=None):
        r = MagicMock()
        r.first.return_value = next(items)
        return r

    db.execute.side_effect = _exec
    db.connection.return_value = AsyncMock()
    # The address resolution runs inside a savepoint (db.begin_nested()); a mock
    # session has to answer that as an async context manager.
    db.begin_nested = MagicMock(return_value=AsyncMock())
    return db


def activation_row():
    return MagicMock(tid=TID, tstatus="active", allow_data=False, activation_theme={})


def cart_row(items):
    return MagicMock(id=uuid.uuid4(), items=items)


def add_script(cart=...):
    # Bypass on, activation, bypass off, bind (same shape as
    # test_public_forms.ok_script), then cart select and/or the write.
    out = [None, activation_row(), None, None]
    if cart is not ...:
        out.append(cart)
    return out


GOOD_ADD = make_form([("product", PRODUCT), ("website", "")])


def patched(item={"name": "Lens"}):
    return patch(_MODULES, new=AsyncMock(return_value=[])), \
           patch(_CARDS, new=AsyncMock(return_value=item))


class PublicCartTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        def no_db():
            raise ConnectionRefusedError("offline test")
        counter = patch.object(ratelimit, "_open_session", no_db)
        counter.start()
        self.addCleanup(counter.stop)
        ratelimit._degraded = True
        self.addCleanup(setattr, ratelimit, "_degraded", False)
        # The stock guard is exercised in test_public_stock_guard.py; here the
        # product is not stock-counted, so the guard is inert and these tests
        # keep pinning the cart/checkout mechanics alone.
        stock_guard = patch('app.activities.general.modules.inventory.storefront.stock.stock_state', new=AsyncMock(return_value=(None, {})))
        stock_guard.start()
        self.addCleanup(stock_guard.stop)
        pc._cart_hits.clear()
        self._saved_host = pp.settings.PUBLIC_SITE_HOST
        pp.settings.PUBLIC_SITE_HOST = HOST

    def tearDown(self):
        pp.settings.PUBLIC_SITE_HOST = self._saved_host

    async def test_shared_counter_denial_stops_cart_without_database_reads(self):
        db = AsyncMock()
        shared = AsyncMock(return_value=False)
        with patch.object(ratelimit, "allow", shared):
            with self.assertRaises(pc.HTTPException) as cm:
                await pc.cart_add("site", "shop", make_request(form=GOOD_ADD), db)
        self.assertEqual(cm.exception.status_code, 429)
        self.assertEqual(shared.await_args.args[:3], (f"cart:203.0.113.10:{HOST}:site", 60, 20))
        db.execute.assert_not_called()

    async def test_bad_host_and_slug_are_generic_404_without_db(self):
        db = AsyncMock()
        m1, m2 = patched()
        with m1, m2:
            for slug, path in (("Bad_Slug", "shop"), ("site", "x" * 81)):
                with self.assertRaises(pc.HTTPException) as cm:
                    await pc.cart_add(slug, path, make_request(form=GOOD_ADD), db)
                self.assertEqual(cm.exception.status_code, 404, (slug, path))
            with self.assertRaises(pc.HTTPException) as cm:
                await pc.cart_add("site", "shop", make_request(host="evil.example", form=GOOD_ADD), db)
            self.assertEqual(cm.exception.status_code, 404)
        db.execute.assert_not_called()

    async def test_foreign_origin_is_404(self):
        db = AsyncMock()
        m1, m2 = patched()
        with m1, m2:
            with self.assertRaises(pc.HTTPException) as cm:
                await pc.cart_add("site", "shop",
                                  make_request(form=GOOD_ADD, origin="https://evil.example"), db)
            self.assertEqual(cm.exception.status_code, 404)
        db.execute.assert_not_called()

    async def test_rate_limit_429s_over_limit_posts(self):
        pc._cart_hits[f"203.0.113.10:{HOST}:site"] = [1e12] * pc._CART_RATE_MAX_REQUESTS
        db = AsyncMock()
        m1, m2 = patched()
        with m1, m2:
            with self.assertRaises(pc.HTTPException) as cm:
                await pc.cart_add("site", "shop", make_request(form=GOOD_ADD), db)
            self.assertEqual(cm.exception.status_code, 429)
        db.execute.assert_not_called()

    async def test_honeypot_gets_fake_success_and_stores_nothing(self):
        db = AsyncMock()
        m1, m2 = patched()
        with m1, m2:
            res = await pc.cart_add("site", "shop",
                                    make_request(form=make_form([("product", PRODUCT),
                                                                 ("website", "http://spam")])), db)
        self.assertEqual(res.status_code, 303)
        self.assertEqual(res.headers["location"], "/site/site/shop")
        db.execute.assert_not_called()

    async def test_bad_keys_product_and_qty_are_400(self):
        m1, m2 = patched()
        variants = (
            [("qty", "1"), ("website", "")],                       # missing product
            [("product", "not-a-uuid"), ("website", "")],
            [("product", PRODUCT.upper()), ("website", "")],       # non-canonical uuid
            [("product", PRODUCT), ("product", PRODUCT)],          # duplicated key
            [("product", PRODUCT), ("qty", "abc"), ("website", "")],
            [("product", PRODUCT), ("qty", "-1"), ("website", "")],
            [("product", PRODUCT), ("qty", "1000"), ("website", "")],
            [("product", PRODUCT), ("extra", "x"), ("website", "")],
        )
        for pairs in variants:
            pc._cart_hits.clear()
            db = AsyncMock()
            with m1, m2:
                with self.assertRaises(pc.HTTPException) as cm:
                    await pc.cart_add("site", "shop", make_request(form=make_form(pairs)), db)
                self.assertEqual(cm.exception.status_code, 400, pairs)
            db.execute.assert_not_called()

    async def test_oversize_body_is_404(self):
        db = AsyncMock()
        m1, m2 = patched()
        with m1, m2:
            with self.assertRaises(pc.HTTPException) as cm:
                await pc.cart_add("site", "shop",
                                  make_request(form=GOOD_ADD, content_length=str(pc._MAX_BODY_BYTES + 1)), db)
            self.assertEqual(cm.exception.status_code, 404)
            with self.assertRaises(pc.HTTPException) as cm:
                await pc.cart_add("site", "shop",
                                  make_request(form=GOOD_ADD, body_chunks=(b"x" * (pc._MAX_BODY_BYTES + 1),)), db)
            self.assertEqual(cm.exception.status_code, 404)

    async def test_unexposable_product_redirects_without_writing(self):
        for item in (None, SourceUnavailable("no")):
            pc._cart_hits.clear()
            db = db_scripted([None, activation_row(), None, None])
            m1 = patch(_MODULES, new=AsyncMock(return_value=[]))
            if isinstance(item, Exception):
                m2 = patch(_CARDS, new=AsyncMock(side_effect=item))
            else:
                m2 = patch(_CARDS, new=AsyncMock(return_value=None))
            with m1, m2:
                res = await pc.cart_add("site", "shop", make_request(form=GOOD_ADD, cookie=TOKEN), db)
            self.assertEqual(res.status_code, 303)
            self.assertEqual(res.headers["location"], "/site/site/shop")
            self.assertNotIn("set-cookie", res.headers)
            self.assertEqual(db.execute.await_count, 4)  # activation x3 + bind only
            db.commit.assert_not_awaited()

    async def test_add_without_cookie_creates_cart_and_sets_cookie(self):
        db = db_scripted([None, activation_row(), None, None, None])  # +INSERT
        m1, m2 = patched()
        with m1, m2:
            res = await pc.cart_add("site", "shop", make_request(form=GOOD_ADD, query={"lang": "en"}), db)
        self.assertEqual(res.status_code, 303)
        self.assertEqual(res.headers["location"], f"/site/site/shop?cart_added={PRODUCT}&lang=en")
        cookie = res.headers["set-cookie"]
        self.assertIn(f"{pc._CART_COOKIE}=", cookie)
        self.assertIn("HttpOnly", cookie)
        self.assertIn("Path=/", cookie)
        self.assertIn("samesite=lax", cookie.lower())
        insert_call = db.execute.await_args_list[4]
        params = insert_call.args[1]
        self.assertEqual(params["items"], f'[{{"p": "{PRODUCT}", "q": 1}}]')
        self.assertEqual(len(params["h"]), 64)
        db.commit.assert_awaited()

    async def test_add_lands_the_visitor_on_the_record_they_added(self):
        # An add from a product page returns the visitor to that record's public
        # address, not to the bare page shape, so the page they land on still
        # shows the product they just added. The address is resolved after the
        # commit and after the tenant is bound again, so the session is blind
        # until the re-bind: BlindAtCommit fails the test if the code reads the
        # address before that.
        pc._cart_hits.clear()
        # add_script: bypass on, activation, bypass off, bind; then the write;
        # then the re-bind that follows the commit.
        db = db_scripted(add_script() + [None, None])
        blind = BlindAtCommit(db)
        m1, m2 = patched()
        m3 = patch(_SLUG, new=MagicMock(return_value=AsyncMock(return_value="ryzen-3-4300g")))
        with m1, m2, m3:
            res = await pc.cart_add("site", "product", make_request(form=GOOD_ADD, query={"lang": "en"}), db)
        self.assertEqual(res.status_code, 303)
        self.assertEqual(res.headers["location"], f"/site/site/product/ryzen-3-4300g?cart_added={PRODUCT}&lang=en")
        self.assertEqual(blind.violations, [])
        db.commit.assert_awaited()

    async def test_an_arabic_record_slug_is_percent_encoded_in_the_redirect(self):
        # An HTTP header value is latin-1: handing the Arabic slug straight to
        # the header raised UnicodeEncodeError and answered every add a 500 on
        # the live switch (#361). RedirectResponse encodes it.
        pc._cart_hits.clear()
        db = db_scripted(add_script() + [None, None])
        m1, m2 = patched()
        m3 = patch(_SLUG, new=MagicMock(return_value=AsyncMock(return_value="بروسيسور-رايزن-3-4300g")))
        with m1, m2, m3:
            res = await pc.cart_add("site", "product", make_request(form=GOOD_ADD, query={"lang": "ar"}), db)
        self.assertEqual(res.status_code, 303)
        self.assertEqual(
            res.headers["location"],
            f"/site/site/product/%D8%A8%D8%B1%D9%88%D8%B3%D9%8A%D8%B3%D9%88%D8%B1-%D8%B1%D8%A7%D9%8A%D8%B2%D9%86-3-4300g?cart_added={PRODUCT}&lang=ar")
        self.assertTrue(res.headers["location"].isascii())

    async def test_a_broken_address_lookup_never_breaks_the_add(self):
        # The redirect is a nicety: a lookup that blows up keeps the plain page
        # and leaves the cart write intact. It runs after the commit, so it
        # cannot take the write down with it either.
        pc._cart_hits.clear()
        db = db_scripted(add_script() + [None, None])
        m1, m2 = patched()
        m3 = patch(_SLUG, new=MagicMock(side_effect=RuntimeError("boom")))
        with m1, m2, m3:
            res = await pc.cart_add("site", "product", make_request(form=GOOD_ADD, query={"lang": "en"}), db)
        self.assertEqual(res.status_code, 303)
        self.assertEqual(res.headers["location"], f"/site/site/product?cart_added={PRODUCT}&lang=en")
        self.assertTrue(any("INSERT INTO site_carts" in str(c.args[0])
                            for c in db.execute.await_args_list))
        db.commit.assert_awaited()

    async def test_add_with_a_closed_cart_mints_a_fresh_token(self):
        # A shopper whose cart became an order (or expired) still holds the old
        # cookie. Reusing that token collides with ux_site_carts_tenant_token and
        # answered 409, which locked them out of adding anything ever again.
        db = db_scripted(add_script(cart=None) + [None])  # +INSERT
        m1, m2 = patched()
        with m1, m2:
            res = await pc.cart_add("site", "shop", make_request(form=GOOD_ADD, cookie=TOKEN), db)
        self.assertEqual(res.status_code, 303)
        cookie = res.headers["set-cookie"]
        self.assertIn(f"{pc._CART_COOKIE}=", cookie)
        self.assertNotIn(f"{pc._CART_COOKIE}={TOKEN}", cookie)
        insert_call = db.execute.await_args_list[-1]
        self.assertIn("INSERT INTO site_carts", str(insert_call.args[0]))
        self.assertNotEqual(insert_call.args[1]["h"], pc._token_hash(TOKEN))
        self.assertEqual(len(insert_call.args[1]["h"]), 64)

    async def test_add_with_cookie_updates_existing_cart(self):
        db = db_scripted(add_script(cart_row([{"p": PRODUCT, "q": 2}])) + [None])  # +UPDATE
        m1, m2 = patched()
        with m1, m2:
            res = await pc.cart_add("site", "shop", make_request(form=GOOD_ADD, cookie=TOKEN), db)
        self.assertEqual(res.status_code, 303)
        self.assertNotIn("set-cookie", res.headers)
        update_call = db.execute.await_args_list[5]
        self.assertEqual(update_call.args[1]["items"], f'[{{"p": "{PRODUCT}", "q": 3}}]')
        db.commit.assert_awaited()

    async def test_a_signed_in_visitors_cart_names_them_and_a_guest_never_clears_it(self):
        # #521: a customer's cart is kept 90 days, a guest's 30 (cart_retention.py), so the write
        # records who changed it. The id is the session cookie's; signing out keeps it.
        customer = uuid.uuid4()
        signed_in = patch.object(pc, "_visitor", new=AsyncMock(return_value={"customer_id": customer}))
        db = db_scripted(add_script(cart=None) + [None])  # +INSERT
        m1, m2 = patched()
        with m1, m2, signed_in:
            await pc.cart_add("site", "shop", make_request(form=GOOD_ADD, cookie=TOKEN), db)
        insert_call = db.execute.await_args_list[-1]
        self.assertIn("customer_id", str(insert_call.args[0]))
        self.assertEqual(insert_call.args[1]["c"], customer)

        guest = patch.object(pc, "_visitor", new=AsyncMock(return_value=None))
        db = db_scripted(add_script(cart_row([{"p": PRODUCT, "q": 2}])) + [None])  # +UPDATE
        m1, m2 = patched()
        with m1, m2, guest:
            await pc.cart_add("site", "shop", make_request(form=GOOD_ADD, cookie=TOKEN), db)
        update_call = db.execute.await_args_list[-1]
        self.assertIn("customer_id = COALESCE(CAST(:c AS uuid), customer_id)", str(update_call.args[0]))
        self.assertIsNone(update_call.args[1]["c"])

    async def test_set_zero_removes_the_line(self):
        db = db_scripted(add_script(cart_row([{"p": PRODUCT, "q": 2}])) + [None])  # +UPDATE
        m1, m2 = patched()
        with m1, m2:
            res = await pc.cart_set("site", "shop",
                                    make_request(form=make_form([("product", PRODUCT), ("qty", "0"),
                                                                 ("website", "")]), cookie=TOKEN), db)
        self.assertEqual(res.status_code, 303)
        update_call = db.execute.await_args_list[5]
        self.assertEqual(update_call.args[1]["items"], "[]")
        db.commit.assert_awaited()

    async def test_set_requires_qty(self):
        db = AsyncMock()
        m1, m2 = patched()
        with m1, m2:
            with self.assertRaises(pc.HTTPException) as cm:
                await pc.cart_set("site", "shop", make_request(form=GOOD_ADD), db)
            self.assertEqual(cm.exception.status_code, 400)

    async def test_full_cart_drops_new_lines_without_oracle(self):
        full = [{"p": str(uuid.uuid4()), "q": 1} for _ in range(pc._MAX_ITEMS)]
        other = "c3d186ce-54ce-6035-b756-e64189827e71"
        db = db_scripted(add_script(cart_row(full)))
        m1, m2 = patched()
        with m1, m2:
            res = await pc.cart_add("site", "shop",
                                    make_request(form=make_form([("product", other), ("website", "")]),
                                                 cookie=TOKEN), db)
        self.assertEqual(res.status_code, 303)
        self.assertEqual(db.execute.await_count, 5)  # activation x3 + bind + select; no write
        db.commit.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()


BUY_NOW = make_form([("product", PRODUCT), ("website", ""), ("go", "checkout")])


class BuyNow(unittest.IsolatedAsyncioTestCase):
    """«اشتري دلوقتي» (sf2 trial gap b): the same add, then on to the checkout page."""

    setUp = PublicCartTests.setUp
    tearDown = PublicCartTests.tearDown

    async def test_buy_now_adds_and_opens_the_checkout(self):
        db = db_scripted(add_script() + [None, None])
        m1, m2 = patched()
        onward = AsyncMock(return_value="/checkout")
        with m1, m2, patch("website_api.routers.public_pages._function_page_path", new=onward):
            res = await pc.cart_add("site", "product", make_request(form=BUY_NOW, query={"lang": "en"}), db)
        self.assertEqual(res.status_code, 303)
        self.assertEqual(res.headers["location"], "/site/site/checkout?lang=en")
        self.assertEqual(onward.await_args.args[-1], "checkout")
        self.assertTrue(any("INSERT INTO site_carts" in str(c.args[0]) for c in db.execute.await_args_list))

    async def test_without_a_checkout_page_it_opens_the_cart_and_without_either_it_stays(self):
        for pages, where in (([None, "/cart"], "/site/site/cart?lang=en"),
                             ([None, None], f"/site/site/shop?cart_added={PRODUCT}&lang=en")):
            pc._cart_hits.clear()
            db = db_scripted(add_script() + [None, None, None])
            m1, m2 = patched()
            with m1, m2, patch("website_api.routers.public_pages._function_page_path", new=AsyncMock(side_effect=pages)):
                res = await pc.cart_add("site", "shop", make_request(form=BUY_NOW, query={"lang": "en"}), db)
            self.assertEqual(res.headers["location"], where)

    async def test_anything_else_in_go_is_refused(self):
        for bad in ("cart", "https://evil.example"):
            db = db_scripted(add_script())
            with self.assertRaises(pc.HTTPException) as cm:
                await pc.cart_add("site", "shop", make_request(form=make_form([("product", PRODUCT), ("website", ""), ("go", bad)])), db)
            self.assertEqual(cm.exception.status_code, 400)
