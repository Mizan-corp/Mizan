"""Visitor checkout: POST /cart/{slug}/{page}/checkout (store commerce slice 4).

Pins: the boundary matches the cart mutations (host/slug, Origin allowlist,
honeypot fake success, exact keys, no duplicates, 400 on bad fields); the
order is re-priced from the consent-checked route reader (posted prices mean
nothing), created COD/unpaid/pending with one order per cart (a converted
cart redirects to its own confirmation); the order gets the workspace's next
code and exact money (E1-01), and the confirmation address carries the
order's secret token, which opens the confirmation in any browser while the
cart cookie keeps opening it in the one that ordered; a line that can't be sold (unexposable,
unpriced, another currency) refuses the order until the visitor goes on without it; the phone is
required and never silently truncated; checkout posts face a stricter rate
limit than cart mutations.
DB is mocked like test_public_cart.py.
"""
import json
import types
from http.cookies import SimpleCookie
import unittest
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

import os, sys
from pathlib import Path
os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
os.environ.setdefault('PUBLIC_SITE_HOST', 'sites.example')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'system' / 'core' / 'backend'))

from app.framework.storefront_runtime import SourceUnavailable
from website_api import checkout_cookie, ratelimit
from website_api.routers import public_cart as pc
from website_api.routers import public_pages as pp

TID = uuid.UUID("a1b975ac-32ac-4813-9b35-e43069616c5f")
HOST = "sites.example"
PRODUCT_A = "b2c975ac-32ac-4813-9b35-e43069616c5f"
PRODUCT_B = "c3d186ce-54ce-6035-b756-e64189827e71"
TOKEN = "a" * 43
ORDER_TOKEN = "0123456789abcdef" * 2
CODE = "ORD-2612-0001"

_CARDS = 'app.activities.general.modules.inventory.storefront.cards.read_route_item'
_NAMES = 'app.activities.general.modules.inventory.storefront.cards.names_for_cart'
_MODULES = 'website_api.routers.public_cart.get_active_modules'
_MODELS = 'app.activities.general.modules.storefront.models'


class FakeOrder:
    """The endpoint's ORM write, captured without the mapper machinery."""

    def __init__(self, **kw):
        self.__dict__.update(kw)
        self.items = []


class FakeItem:
    def __init__(self, **kw):
        self.__dict__.update(kw)


class FakeForm(dict):
    def multi_items(self):
        return list(self._items)


def make_form(pairs):
    form = FakeForm(pairs)
    form._items = list(pairs)
    return form


GOOD_FORM = make_form([("name", "Ammar"), ("phone", "01001234567"),
                       ("address", "1 Main St"), ("notes", "call first"), ("website", "")])


def make_request(host=HOST, ip="203.0.113.10", form=GOOD_FORM, query=None, origin="default",
                 content_length=None, cookie=TOKEN, account_cookie=None):
    async def _form():
        return form if form is not None else make_form([])

    async def _stream():
        yield b""

    headers = {"host": host}
    if origin == "default":
        headers["origin"] = f"https://{host}"
    elif origin is not None:
        headers["origin"] = origin
    if content_length is not None:
        headers["content-length"] = content_length
    cookies = {pc._CART_COOKIE: cookie} if cookie else {}
    if account_cookie:
        cookies["mizan_acct_site"] = account_cookie
    return types.SimpleNamespace(headers=headers, client=types.SimpleNamespace(host=ip),
                                 query_params=query or {}, form=_form,
                                 stream=lambda: _stream(), cookies=cookies)


def db_scripted(results):
    """Each entry: the value .first() returns; a ("rc", n) tuple sets rowcount."""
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


def kept(res) -> dict:
    """What the answer left of the visitor's typing in their browser (checkout_cookie.py)."""
    cookie = SimpleCookie()
    for header in res.headers.getlist("set-cookie"):
        cookie.load(header)
    found = cookie[checkout_cookie.NAME]
    assert found["path"] == "/site/site/home" and found["httponly"] and found["max-age"] == "1800", found
    return checkout_cookie.read(types.SimpleNamespace(cookies={checkout_cookie.NAME: found.value}), pc.DRAFT_LIMITS)


def activation_row():
    return MagicMock(tid=TID, tstatus="active", allow_data=False, activation_theme={})


def cart_row(items, status="open", order_number=None, access_token=None):
    return MagicMock(id=uuid.uuid4(), items=items, status=status, order_number=order_number,
                     access_token=access_token)


def script(cart=..., claim=("rc", 1), with_final_update=True):
    """Bypass on, activation, bypass off, bind, then cart select, the
    conditional claim update, and the final order_number update."""
    out = [None, activation_row(), None, None]
    if cart is not ...:
        out.append(cart)
    if claim is not ...:
        out.append(claim)
    if with_final_update:
        out.append(("rc", 1))
    return out


# A checkout refused before the cart is read: the activation triple and nothing more. What was typed is
# never written (checkout_cookie.py): a further statement would run out of answers here.
REFUSED = [None, activation_row(), None]


def price(amount, currency="EGP"):
    return {"schema": "mizan.money.experimental.v0", "amount": amount, "currency": currency}


def patched(reader):
    return (patch(_MODULES, new=AsyncMock(return_value=[])), patch(_CARDS, new=reader),
            patch(f"{_MODELS}.StorefrontOrder", FakeOrder),
            patch(f"{_MODELS}.StorefrontOrderItem", FakeItem))


def with_patches(reader, fn):
    p1, p2, p3, p4 = patched(reader)
    with p1, p2, p3, p4:
        return fn()


class PublicCheckoutTests(unittest.IsolatedAsyncioTestCase):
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
        # The workspace's next code (platform/archive/numbering.py) is pinned against the database
        # in system/erp/backend/tests/test_site_order_codes.py.
        codes = patch('app.activities.general.modules.storefront.service.next_order_code',
                      new=AsyncMock(return_value=CODE))
        codes.start()
        self.addCleanup(codes.stop)
        pc._cart_hits.clear()
        pc._checkout_hits.clear()
        self._saved_host = pp.settings.PUBLIC_SITE_HOST
        pp.settings.PUBLIC_SITE_HOST = HOST

    def tearDown(self):
        pp.settings.PUBLIC_SITE_HOST = self._saved_host

    async def test_shared_checkout_limit_is_separate_from_cart_limit(self):
        db = AsyncMock()
        shared = AsyncMock(side_effect=[True, False])
        with patch.object(ratelimit, "allow", shared):
            with self.assertRaises(pc.HTTPException) as cm:
                await pc.cart_checkout("site", "home", make_request(), db)
        self.assertEqual(cm.exception.status_code, 429)
        calls = shared.await_args_list
        self.assertTrue(calls[0].args[0].startswith("cart:"))
        self.assertTrue(calls[1].args[0].startswith("checkout:"))
        self.assertEqual(calls[1].args[1:3], (60, 5))
        db.execute.assert_not_called()

    async def test_creates_repriced_cod_order_and_converts_cart(self):
        items = [{"p": PRODUCT_A, "q": 2}, {"p": PRODUCT_B, "q": 1}]
        db = db_scripted(script(cart=cart_row(items)))
        reader = AsyncMock(side_effect=[
            {"name": "Lens", "price": price("12.50")},
            {"name": "Strap", "price": price("5.00")},
        ])
        p1, p2, p3, p4 = patched(reader)
        with p1, p2, p3, p4:
            res = await pc.cart_checkout("site", "home", make_request(query={"lang": "en"}), db)
        self.assertEqual(res.status_code, 303)
        loc = res.headers["location"]
        db.add.assert_called_once()
        order = db.add.call_args.args[0]
        self.assertEqual(order.order_number, CODE)
        self.assertRegex(order.access_token, r"^[0-9a-f]{32}$")
        self.assertEqual(loc, f"/site/site/home?ordered={CODE}&t={order.access_token}&lang=en")
        self.assertEqual(order.tenant_id, TID)
        self.assertEqual(order.customer_name, "Ammar")
        self.assertEqual(order.customer_phone, "+201001234567")  # the country profile's one shape (E1-03)
        self.assertEqual(order.delivery_address, "1 Main St")
        self.assertEqual(order.notes, "call first")
        self.assertEqual(order.payment_method, "cod")
        self.assertEqual(order.payment_status, "unpaid")
        self.assertEqual(order.status, "pending")
        # 12.50 x 2 + 5.00 x 1, server-computed, in exact money (no float on the way).
        self.assertEqual((order.subtotal, order.total_amount, order.delivery_fee, order.discount_amount),
                         (Decimal("30.00"), Decimal("30.00"), Decimal("0.00"), Decimal("0.00")))
        self.assertTrue(all(isinstance(v, Decimal) for v in (order.subtotal, order.total_amount,
                                                             order.delivery_fee, order.discount_amount)))
        self.assertEqual(len(order.items), 2)
        self.assertEqual(order.items[0].product_name, "Lens")
        self.assertEqual((order.items[0].unit_price, order.items[0].total_price), (Decimal("12.50"), Decimal("25.00")))
        self.assertIsInstance(order.items[0].unit_price, Decimal)
        self.assertEqual(order.items[0].quantity, 2)
        self.assertEqual(order.items[0].product_id, uuid.UUID(PRODUCT_A))
        # Placing the order drops any draft a refusal kept (sf7 trial).
        self.assertTrue(any("SET status = 'converted'" in sql for sql, _ in db.executed))
        # The cart carries the order number and is cleared.
        final = db.executed[-1][1]
        self.assertEqual(final["n"], order.order_number)

    async def test_a_line_keeps_both_of_the_products_names(self):
        # E1-06: the line keeps the product's name and its English name, as the order keeps its
        # zone's, whatever page it was bought on; a product with no English keeps none.
        items = [{"p": PRODUCT_A, "q": 1}, {"p": PRODUCT_B, "q": 1}]
        db = db_scripted(script(cart=cart_row(items)))
        reader = AsyncMock(side_effect=[
            {"name": "Lens", "names": {"name": "عدسة", "name_en": "Lens"}, "price": price("12.50")},
            {"name": "حزام", "names": {"name": "حزام", "name_en": None}, "price": price("5.00")},
        ])
        p1, p2, p3, p4 = patched(reader)
        with p1, p2, p3, p4:
            res = await pc.cart_checkout("site", "home", make_request(query={"lang": "en"}), db)
        self.assertEqual(res.status_code, 303)
        order = db.add.call_args.args[0]
        self.assertEqual([(i.product_name, i.product_name_en) for i in order.items], [("عدسة", "Lens"), ("حزام", None)])
        self.assertEqual(reader.await_args_list[0].args[3], ("name", "names", "price", "prescription"))

    async def test_a_signed_in_checkout_links_the_order_to_the_account(self):
        # D7: the customer id comes from the session cookie's row, never the form.
        customer_id = uuid.uuid4()
        visitor_row = MagicMock(session_id=uuid.uuid4(), customer_id=customer_id,
                                phone_e164="+201012345678", name="منى",
                                last_seen_at=datetime.now(timezone.utc))
        out = [None, activation_row(), None, None, visitor_row,
               cart_row([{"p": PRODUCT_A, "q": 1}]), ("rc", 1), ("rc", 1)]
        db = db_scripted(out)
        p1, p2, p3, p4 = patched(AsyncMock(return_value={"name": "Lens", "price": price("1.00")}))
        with p1, p2, p3, p4:
            res = await pc.cart_checkout("site", "home", make_request(account_cookie="a" * 43), db)
        self.assertEqual(res.status_code, 303)
        order = db.add.call_args.args[0]
        self.assertEqual(order.customer_id, customer_id)
        self.assertEqual(order.customer_phone, "+201001234567")  # what the visitor typed, normalized

    async def test_a_guest_checkout_leaves_the_link_empty(self):
        db = db_scripted(script(cart=cart_row([{"p": PRODUCT_A, "q": 1}])))
        p1, p2, p3, p4 = patched(AsyncMock(return_value={"name": "Lens", "price": price("1.00")}))
        with p1, p2, p3, p4:
            res = await pc.cart_checkout("site", "home", make_request(), db)
        self.assertEqual(res.status_code, 303)
        self.assertIsNone(db.add.call_args.args[0].customer_id)

    async def test_converted_cart_redirects_to_its_own_confirmation(self):
        db = db_scripted(script(cart=cart_row([], status="converted", order_number="ORD-202612-0001",
                                              access_token=ORDER_TOKEN),
                                claim=..., with_final_update=False))
        p1, p2, p3, p4 = patched(AsyncMock())
        with p1, p2, p3, p4:
            res = await pc.cart_checkout("site", "home", make_request(), db)
        self.assertEqual(res.headers["location"], f"/site/site/home?ordered=ORD-202612-0001&t={ORDER_TOKEN}")
        db.add.assert_not_called()
        # The cart's order and its token come in the one read, within the bound workspace.
        self.assertIn("storefront_orders", db.executed[4][0])

    async def test_an_order_without_a_token_redirects_as_before(self):
        db = db_scripted(script(cart=cart_row([], status="converted", order_number="ORD-202612-0001"),
                                claim=..., with_final_update=False))
        p1, p2, p3, p4 = patched(AsyncMock())
        with p1, p2, p3, p4:
            res = await pc.cart_checkout("site", "home", make_request(), db)
        self.assertEqual(res.headers["location"], "/site/site/home?ordered=ORD-202612-0001")

    async def test_racing_double_submit_creates_no_second_order(self):
        other = cart_row([], status="converted", order_number="ORD-202612-0002", access_token=ORDER_TOKEN)
        out = [None, activation_row(), None, None, cart_row([{"p": PRODUCT_A, "q": 1}]),
               ("rc", 0), other]
        db = db_scripted(out)
        p1, p2, p3, p4 = patched(AsyncMock())
        with p1, p2, p3, p4:
            res = await pc.cart_checkout("site", "home", make_request(), db)
        self.assertEqual(res.headers["location"], f"/site/site/home?ordered=ORD-202612-0002&t={ORDER_TOKEN}")
        db.add.assert_not_called()

    async def test_empty_cart_and_no_cart_create_no_order_and_say_so(self):
        for cart in (cart_row([]), None):
            db = db_scripted(script(cart=cart, claim=..., with_final_update=False))
            p1, p2, p3, p4 = patched(AsyncMock())
            with p1, p2, p3, p4:
                res = await pc.cart_checkout("site", "home", make_request(), db)
            self.assertEqual(res.headers["location"], "/site/site/home?cart_error=empty")
            self.assertEqual(kept(res)["name"], "Ammar")
            db.add.assert_not_called()

    async def test_a_line_that_cannot_be_sold_is_never_dropped_in_silence(self):
        # Hidden, unpriced, or in another currency than the rest: no order without it until the
        # visitor says so, and the cart stays open.
        items = [{"p": PRODUCT_A, "q": 1}, {"p": PRODUCT_B, "q": 1}]
        good = {"name": "Strap", "price": price("5.00")}
        for bad in (SourceUnavailable("revoked"), None, {"name": "Lens", "price": None},
                    {"name": "Lens", "price": price("5.00", "USD")}):
            db = db_scripted(script(cart=cart_row(items), with_final_update=False))
            p1, p2, p3, p4 = patched(AsyncMock(side_effect=[good, bad]))
            with p1, p2, p3, p4, patch(_NAMES, new=AsyncMock(return_value={PRODUCT_B: "Lens"})):
                res = await pc.cart_checkout("site", "home", make_request(), db)
            self.assertEqual(res.headers["location"], "/site/site/home?cart_error=checkout_items")
            self.assertEqual(kept(res)["name"], "Ammar")
            db.add.assert_not_called()
            db.rollback.assert_called()

    async def test_going_on_without_a_product_takes_it_out_first(self):
        full = cart_row([{"p": PRODUCT_A, "q": 2}, {"p": PRODUCT_B, "q": 1}])
        db = db_scripted([None, activation_row(), None, None, full, ("rc", 1)]
                         + script(cart=cart_row([{"p": PRODUCT_B, "q": 1}]))[3:])
        form = make_form([("name", "Mona"), ("phone", "01012345678"), ("without", PRODUCT_A), ("website", "")])
        p1, p2, p3, p4 = patched(AsyncMock(return_value={"name": "Strap", "price": price("5.00")}))
        with p1, p2, p3, p4:
            res = await pc.cart_checkout("site", "home", make_request(form=form), db)
        self.assertIn("ordered=", res.headers["location"])
        (read, asked), (_, kept_lines) = db.executed[4:6]
        self.assertIn("status = 'open'", read)
        self.assertEqual(asked["h"], pc._token_hash(TOKEN))
        self.assertEqual((json.loads(kept_lines["items"]), kept_lines["id"]), ([{"p": PRODUCT_B, "q": 1}], full.id))

    async def test_missing_phone_or_name_goes_back_to_the_form_with_what_was_typed(self):
        # sf7 trial: a refusal no longer ends on a bare 400 page; the form comes back filled.
        for pairs, reason in (([("name", "Ammar"), ("website", "")], "phone"),
                              ([("name", "   "), ("phone", "01001234567"), ("website", "")], "name")):
            db = db_scripted(REFUSED)
            res = await pc.cart_checkout("site", "home", make_request(form=make_form(pairs)), db)
            self.assertEqual(res.headers["location"], f"/site/site/home?cart_error={reason}")
            self.assertEqual(kept(res), {k: v for k, v in pairs if v.strip()})
            db.add.assert_not_called()

    async def test_every_way_of_writing_an_egyptian_mobile_is_one_number(self):
        # E1-03: the checkout takes the number through the workspace's country profile.
        for typed in ("01001234567", "+201001234567", "+20 100 123 4567", "00201001234567", "٠١٠٠١٢٣٤٥٦٧"):
            form = make_form([("name", "Ammar"), ("phone", typed), ("website", "")])
            db = db_scripted(script(cart=cart_row([{"p": PRODUCT_A, "q": 1}])))
            p1, p2, p3, p4 = patched(AsyncMock(return_value={"name": "Lens", "price": price("1.00")}))
            with p1, p2, p3, p4:
                res = await pc.cart_checkout("site", "home", make_request(form=form), db)
            self.assertEqual(res.status_code, 303, typed)
            self.assertEqual(db.add.call_args.args[0].customer_phone, "+201001234567", typed)

    async def test_a_number_from_elsewhere_goes_back_to_the_form_and_places_nothing(self):
        for typed in ("+447911123456", "00966512345678", "0223456789", "12345"):
            form = make_form([("name", "Ammar"), ("phone", typed), ("website", "")])
            # The activation triple only: the cart is never read, claimed or converted.
            db = db_scripted(REFUSED)
            res = await pc.cart_checkout("site", "home", make_request(form=form, query={"lang": "en"}), db)
            self.assertEqual(res.status_code, 303, typed)
            self.assertEqual(res.headers["location"], "/site/site/home?cart_error=phone&lang=en", typed)
            self.assertEqual(kept(res), {"name": "Ammar", "phone": typed}, typed)
            self.assertNotIn("status = 'converted'", " ".join(sql for sql, _ in db.executed))
            db.add.assert_not_called()

    async def test_a_refused_form_keeps_the_five_fields_and_nothing_else(self):
        # Name, phone, address, notes and the delivery choice, as typed; never the honeypot, the
        # cart's cookie or a field the form does not have.
        form = make_form([("name", "منى"), ("phone", "+447911123456"), ("address", "شارع الجيش"),
                          ("notes", "اتصل قبلها"), ("delivery", "pickup"), ("website", "")])
        res = await pc.cart_checkout("site", "home", make_request(form=form), db_scripted(REFUSED))
        self.assertEqual(kept(res), {"name": "منى", "phone": "+447911123456", "address": "شارع الجيش",
                                     "notes": "اتصل قبلها", "delivery": "pickup"})
        # A delivery value that is not one of the form's shapes is not kept.
        bad = make_form([("name", "منى"), ("phone", "12345"), ("delivery", "<script>"), ("website", "")])
        res = await pc.cart_checkout("site", "home", make_request(form=bad), db_scripted(REFUSED))
        self.assertNotIn("delivery", kept(res))

    async def test_the_answer_that_places_the_order_wipes_what_was_typed(self):
        db = db_scripted(script(cart=cart_row([{"p": PRODUCT_A, "q": 1}])))
        p1, p2, p3, p4 = patched(AsyncMock(return_value={"name": "Lens", "price": price("1.00")}))
        with p1, p2, p3, p4:
            res = await pc.cart_checkout("site", "home", make_request(), db)
        self.assertIn("ordered=", res.headers["location"])
        gone = SimpleCookie(res.headers["set-cookie"])[checkout_cookie.NAME]
        self.assertEqual((gone.value, gone["max-age"], gone["path"]), ("", "0", "/site/site/home"))

    async def test_what_comes_back_from_the_browser_is_only_what_the_form_holds(self):
        def read(value):
            return checkout_cookie.read(types.SimpleNamespace(cookies={checkout_cookie.NAME: value}), pc.DRAFT_LIMITS)

        self.assertEqual(read(checkout_cookie._pack({"name": "منى", "notes": "", "x": "y", "phone": 5, "address": "ش" * 1001})),
                         {"name": "منى"})
        for bad in ("", "x", "a" * 5000, "%%%", checkout_cookie._pack(["name"]), None):
            self.assertEqual(read(bad), {})

    async def test_it_goes_with_the_checkout_page_only(self):
        def paths(**kw):
            return checkout_cookie.paths("shop", "checkout", **kw)

        self.assertEqual(paths(clean=False, lang="en"), ["/site/shop/checkout"])
        self.assertEqual(paths(clean=True), ["/checkout"])
        self.assertEqual(paths(clean=True, lang="en"), ["/checkout", "/en/checkout"])
        self.assertEqual(paths(clean=True, lang="../x"), ["/checkout"])
        self.assertEqual(paths(clean=True, lang="en", home=True), ["/"])
        res = pc.RedirectResponse("/")
        checkout_cookie.wipe(res, make_request(), "shop", "checkout", clean=True)
        gone = "\n".join(res.headers.getlist("set-cookie"))
        for path in ("/", "/checkout", "/en/checkout", "/ar/checkout"):
            self.assertIn(f"Path={path};", gone)

    async def test_texts_too_long_for_a_cookie_cost_the_longest_only(self):
        noise, more = ("".join(chr(0x4e00 + (i * i * step + i * 7919) % 20000) for i in range(800)) for step in (13, 29))
        res = pc.RedirectResponse("/")
        checkout_cookie.keep(res, make_request(), {"name": "منى", "phone": "010", "address": noise[:799], "notes": more},
                             ["/site/site/home"])
        self.assertEqual(kept(res), {"name": "منى", "phone": "010", "address": noise[:799]})

    async def test_overlong_phone_goes_back_and_is_never_truncated_into_an_order(self):
        form = make_form([("name", "Ammar"), ("phone", "0" * 33), ("website", "")])
        db = db_scripted(REFUSED)
        res = await pc.cart_checkout("site", "home", make_request(form=form), db)
        self.assertEqual(res.headers["location"], "/site/site/home?cart_error=phone")
        db.add.assert_not_called()

    async def test_fields_truncate_to_column_limits(self):
        form = make_form([("name", "N" * 200), ("phone", "01001234567"),
                          ("notes", "x" * 1500), ("website", "")])
        db = db_scripted(script(cart=cart_row([{"p": PRODUCT_A, "q": 1}])))
        p1, p2, p3, p4 = patched(AsyncMock(return_value={"name": "Lens", "price": price("12.50")}))
        with p1, p2, p3, p4:
            res = await pc.cart_checkout("site", "home", make_request(form=form), db)
        self.assertEqual(res.status_code, 303)
        order = db.add.call_args.args[0]
        self.assertEqual(len(order.customer_name), 128)
        self.assertEqual(len(order.notes), 1000)

    async def test_honeypot_fakes_success_and_reads_nothing(self):
        form = make_form([("name", "Bot"), ("phone", "1"), ("website", "spammy")])
        db = db_scripted([])
        res = await pc.cart_checkout("site", "home", make_request(form=form), db)
        self.assertEqual(res.status_code, 303)
        db.execute.assert_not_called()

    async def test_unknown_duplicated_or_typed_wrong_keys_are_400(self):
        for form in (make_form([("name", "A"), ("phone", "1"), ("coupon", "X")]),
                     make_form([("name", "A"), ("name", "B"), ("phone", "1")]),
                     make_form([("name", "A"), ("phone", "1"), ("without", "all of them")])):
            db = db_scripted([])
            with self.assertRaises(Exception) as cm:
                await pc.cart_checkout("site", "home", make_request(form=form), db)
            self.assertEqual(getattr(cm.exception, "status_code", None), 400)

    async def test_no_cookie_redirects_without_order(self):
        db = db_scripted(script(cart=..., claim=..., with_final_update=False))
        res = await pc.cart_checkout("site", "home", make_request(cookie=None), db)
        self.assertEqual(res.headers["location"], "/site/site/home?cart_error=empty")
        # The activation triple is read, but the cart table is never touched.
        self.assertEqual(db.execute.await_count, 3)
        db.add.assert_not_called()
    async def test_checkout_rate_limit_429s_over_limit_posts(self):
        db = db_scripted(script(cart=cart_row([{"p": PRODUCT_A, "q": 1}])))
        p1, p2, p3, p4 = patched(AsyncMock(return_value={"name": "Lens", "price": price("1.00")}))
        with p1, p2, p3, p4:
            for _ in range(5):
                await pc.cart_checkout("site", "home", make_request(), db_scripted(
                    script(cart=cart_row([{"p": PRODUCT_A, "q": 1}]))))
            with self.assertRaises(Exception) as cm:
                await pc.cart_checkout("site", "home", make_request(), db)
        self.assertEqual(getattr(cm.exception, "status_code", None), 429)
        self.assertEqual(kept(cm.exception.then(pc.RedirectResponse("/")))["name"], "Ammar")


class CheckoutPrefillTests(unittest.IsolatedAsyncioTestCase):
    """D8: the signed-in visitor's default address is what the checkout form is
    prefilled with, and nothing else is."""

    async def asyncSetUp(self):
        from app.platform.tenancy.context import current_tenant_id

        self.tid = uuid.uuid4()
        self._bound = current_tenant_id.set(self.tid)  # the page binds the site's workspace first

    async def asyncTearDown(self):
        from app.platform.tenancy.context import current_tenant_id

        current_tenant_id.reset(self._bound)

    def _db(self, row):
        db = AsyncMock()
        out = AsyncMock()
        out.first = lambda: row
        db.execute = AsyncMock(return_value=out)
        return db

    async def test_the_default_address_becomes_the_three_field_values(self):
        row = types.SimpleNamespace(recipient_name="منى", phone_e164="+201012345678",
                                    address_text="١٢ شارع النيل")
        db = self._db(row)
        prefill = await pp._checkout_prefill(db, uuid.uuid4())
        self.assertEqual(prefill, {"name": "منى", "phone": "+201012345678",
                                   "address": "١٢ شارع النيل"})
        sql = db.execute.await_args.args[0].text
        self.assertIn("customer_id = :c", sql)
        self.assertIn("is_default", sql)
        self.assertIn("tenant_id = :tid", sql)
        self.assertEqual(db.execute.await_args.args[1]["tid"], self.tid)

    async def test_no_default_address_prefills_nothing(self):
        self.assertIsNone(await pp._checkout_prefill(self._db(None), uuid.uuid4()))

    async def test_an_address_missing_a_field_prefills_nothing(self):
        row = types.SimpleNamespace(recipient_name="منى", phone_e164="+201012345678",
                                    address_text="")
        self.assertIsNone(await pp._checkout_prefill(self._db(row), uuid.uuid4()))

    def test_the_checkout_block_is_found_wherever_it_sits_in_the_tree(self):
        self.assertTrue(pp._has_checkout_block({"type": "checkout", "children": []}))
        self.assertTrue(pp._has_checkout_block(
            {"type": "section", "children": [{"type": "columns", "children": [
                {"type": "checkout"}]}]}))
        self.assertFalse(pp._has_checkout_block(
            {"type": "section", "children": [{"type": "cart"}]}))


if __name__ == "__main__":
    unittest.main()


class DeliveryCheckoutTests(unittest.IsolatedAsyncioTestCase):
    """ADR-020 P2-D4: the visitor picks a zone or pickup, and the server prices it."""
    drives_delivery = True
    setUp = PublicCheckoutTests.setUp
    tearDown = PublicCheckoutTests.tearDown

    ZONE = "d4e297df-65df-7b46-c867-f75291939f82"

    def options(self, pickup=True, free_above=None):
        return {"zones": [{"id": self.ZONE, "name": "السويس", "name_en": "Suez", "fee": "50.00",
                           "free_above": free_above, "active": True, "position": 1}],
                "pickup": {"enabled": True, "address": "المحل", "address_en": None} if pickup else None}

    async def place(self, form, options, items=None):
        items = items or [{"p": PRODUCT_A, "q": 2}]
        # A refusal binds the workspace again and keeps the draft: two more statements.
        db = db_scripted(script(cart=cart_row(items)) + [None, ("rc", 1)])
        p1, p2, p3, p4 = patched(AsyncMock(return_value={"name": "Lens", "price": price("100.00")}))
        with p1, p2, p3, p4, patch("app.platform.site.delivery.checkout_options", new=AsyncMock(return_value=options)):
            res = await pc.cart_checkout("site", "home", make_request(form=make_form(list(form.items()))), db)
        return res, db

    async def test_a_zone_adds_its_fee_to_the_total_and_is_kept_on_the_order(self):
        res, db = await self.place({"name": "منى", "phone": "01001234567", "address": "شارع الجيش",
                                    "delivery": "zone:" + self.ZONE}, self.options())
        self.assertEqual(res.status_code, 303)
        order = db.add.call_args.args[0]
        self.assertEqual((order.delivery_type, order.zone_name, str(order.zone_id)), ("delivery", "السويس", self.ZONE))
        self.assertEqual((order.subtotal, order.delivery_fee, order.total_amount), (200.0, 50.0, 250.0))

    async def test_the_zone_is_free_from_its_threshold(self):
        _res, db = await self.place({"name": "منى", "phone": "01001234567", "address": "شارع الجيش",
                                     "delivery": "zone:" + self.ZONE}, self.options(free_above="150.00"))
        order = db.add.call_args.args[0]
        self.assertEqual((order.delivery_fee, order.total_amount), (0.0, 200.0))

    async def test_pickup_costs_nothing_and_needs_no_address(self):
        _res, db = await self.place({"name": "منى", "phone": "01001234567", "delivery": "pickup"}, self.options())
        order = db.add.call_args.args[0]
        self.assertEqual((order.delivery_type, order.delivery_fee, order.total_amount, order.zone_id), ("pickup", 0.0, 200.0, None))

    async def test_a_zone_the_checkout_does_not_offer_sends_the_visitor_back(self):
        for choice in ("zone:" + str(uuid.uuid4()), None, "pickup"):
            options = self.options(pickup=choice != "pickup")
            form = {"name": "منى", "phone": "01001234567", "address": "x"}
            if choice:
                form["delivery"] = choice
            res, db = await self.place(form, options)
            with self.subTest(choice=choice):
                self.assertEqual(res.status_code, 303)
                self.assertIn("cart_error=zone", res.headers["location"])
                db.add.assert_not_called()
                # The visitor's choice and address come back with the form (sf7 trial).
                self.assertEqual(kept(res), {"name": "منى", "phone": "01001234567", "address": "x",
                                             **({"delivery": choice} if choice else {})})

    async def test_delivery_needs_an_address(self):
        res, db = await self.place({"name": "منى", "phone": "01001234567", "delivery": "zone:" + self.ZONE}, self.options())
        self.assertIn("cart_error=address", res.headers["location"])
        db.add.assert_not_called()
        self.assertEqual(kept(res), {"name": "منى", "phone": "01001234567", "delivery": "zone:" + self.ZONE})

    async def test_no_zones_and_no_pickup_keep_the_checkout_as_it_was(self):
        _res, db = await self.place({"name": "منى", "phone": "01001234567"}, None)
        order = db.add.call_args.args[0]
        self.assertEqual((order.delivery_type, order.delivery_fee, order.total_amount, order.zone_name), ("delivery", 0.0, 200.0, None))


class OrderConfirmationTests(unittest.IsolatedAsyncioTestCase):
    """The confirmation opens for the browser whose cart placed the order (its cookie), or for anyone
    holding the order's secret token (E1-01, ADR-021 D15): the address the checkout redirects to. It
    says where the order is now, as the customer's account page does (sf7)."""

    def setUp(self):
        from app.framework import stages as S

        shipped = [{**st, "hidden": False, "declared": {"name": st["name"], "name_en": st["name_en"], "public": st["public"]}}
                   for st in S.declared("website_order", None)]
        stages = patch("app.framework.stages.stages_for", AsyncMock(return_value=shipped))
        stages.start()
        self.addCleanup(stages.stop)

    async def asyncSetUp(self):
        from app.platform.tenancy.context import current_tenant_id

        self._bound = current_tenant_id.set(uuid.uuid4())  # the page binds the site's workspace first

    async def asyncTearDown(self):
        from app.platform.tenancy.context import current_tenant_id

        current_tenant_id.reset(self._bound)

    def _db(self, cart_number, order):
        db = AsyncMock()
        db.scalar = AsyncMock(return_value=cart_number)
        found = MagicMock()
        found.first.return_value = order
        found.all.return_value = []
        db.execute = AsyncMock(return_value=found)
        return db

    def _order(self, number=CODE, token=ORDER_TOKEN, status="pending"):
        return types.SimpleNamespace(id=uuid.uuid4(), order_number=number, access_token=token,
                                     subtotal=Decimal("30.00"), delivery_fee=Decimal("0.00"),
                                     total_amount=Decimal("30.00"), delivery_type="delivery",
                                     zone_name=None, zone_name_en=None, status=status)

    async def test_it_says_where_the_order_is_cancelled_and_completed_included(self):
        for status, stage in (("pending", ("جديد", "New", "open")), ("cancelled", ("ملغي", "Cancelled", "cancelled")),
                              ("completed", ("مكتمل", "Completed", "done"))):
            with self.subTest(status=status):
                conf = await pp._order_confirmation(self._db(None, self._order(status=status)), None, CODE, "en",
                                                    ORDER_TOKEN)
                self.assertEqual(conf["stage"], {**dict(zip(("name", "name_en", "kind"), stage)), "renamed": False})

    async def test_a_stage_the_shop_renamed_says_so(self):
        """sf8 follow-up: a delivered order's heading is the shop's own name for that stage."""
        from app.framework import stages as S

        shipped = [{**st, "hidden": False, "declared": {"name": st["name"], "name_en": st["name_en"], "public": st["public"]}}
                   for st in S.declared("website_order", None)]
        renamed = [{**st, "name": "اتسلم للعميل", "name_en": "Handed over"} if st["id"] == "completed" else st for st in shipped]
        with patch("app.framework.stages.stages_for", AsyncMock(return_value=renamed)):
            conf = await pp._order_confirmation(self._db(None, self._order(status="completed")), None, CODE, "en",
                                                ORDER_TOKEN)
        self.assertEqual(conf["stage"], {"name": "اتسلم للعميل", "name_en": "Handed over", "kind": "done", "renamed": True})

    async def test_the_cart_cookie_opens_it_as_before(self):
        conf = await pp._order_confirmation(self._db(CODE, self._order()), TOKEN, CODE, "en")
        self.assertEqual(conf["number"], CODE)

    async def test_the_token_opens_it_in_any_browser(self):
        conf = await pp._order_confirmation(self._db(None, self._order()), None, CODE, "en", ORDER_TOKEN)
        self.assertEqual(conf["number"], CODE)

    async def test_a_wrong_or_missing_token_without_the_cookie_shows_nothing(self):
        for token in (None, "f" * 32, ORDER_TOKEN.upper(), ORDER_TOKEN[:-1], ORDER_TOKEN + "0", 7):
            with self.subTest(token=token):
                self.assertIsNone(await pp._order_confirmation(
                    self._db(None, self._order()), None, CODE, "en", token))
        # The cookie of a cart that placed another order does not open this one.
        self.assertIsNone(await pp._order_confirmation(
            self._db("ORD-2612-0002", self._order()), TOKEN, CODE, "en", "f" * 32))

    async def test_a_malformed_token_reads_no_order(self):
        db = self._db(None, self._order())
        self.assertIsNone(await pp._order_confirmation(db, None, CODE, "en", "x' OR 1=1 --"))
        db.execute.assert_not_called()
