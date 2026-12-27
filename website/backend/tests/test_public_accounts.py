"""Visitor account codes: POST /account/{slug}/{page}/(code|verify).

Pins the storefront-accounts boundary (docs/storefront-accounts-design.md):
host/slug strictly validated (404, no DB read); Origin allowlist; honeypot and
an unusable phone answer the same uniform redirect and store nothing; duplicated
or unknown keys are 400; a repeat request inside the cooldown and a phone over
its daily allowance store nothing; the per-(IP, host, slug) fixed window 404s
over-limit posts; a stored code is six digits whose hash is the salted SHA-256
of the plaintext the merchant-visible sender has to show; a wrong code counts an
attempt and burns the code at the cap; a correct code marks the row used, clears
the plaintext copy and creates the customer row.
DB is mocked like test_public_cart.py.
"""
import hashlib
import os
import sys
import types
import unittest
import uuid
from pathlib import Path
from unittest.mock import AsyncMock, patch

from .blind_at_commit import BlindAtCommit

from fastapi import HTTPException

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
os.environ.setdefault('PUBLIC_SITE_HOST', 'sites.example')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'system' / 'core' / 'backend'))

from website_api import limits, ratelimit
from website_api.routers import public_accounts as pa
from website_api.routers import public_pages as pp

TID = uuid.UUID("a1b975ac-32ac-4813-9b35-e43069616c5f")
HOST = "sites.example"
_ACTIVATION = 'website_api.routers.public_accounts._activation'


class FakeForm(dict):
    def multi_items(self):
        return list(self._items)


def make_form(pairs):
    form = FakeForm(pairs)
    form._items = list(pairs)
    return form


def make_request(host=HOST, ip="203.0.113.10", form=None, query=None, origin="default",
                 content_length=None, body_chunks=(), cookies=None):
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
    return types.SimpleNamespace(headers=headers, client=types.SimpleNamespace(host=ip),
                                 query_params=query or {}, form=_form,
                                 stream=lambda: _stream(), cookies=cookies or {})


def db_scripted(results):
    db = AsyncMock()
    items = iter(results)

    async def _execute(*a, **k):
        res = next(items, None)
        out = AsyncMock()
        out.first = lambda: res
        out.scalar = lambda: res
        out.fetchall = lambda: res or []
        out.rowcount = 1
        return out

    db.execute = AsyncMock(side_effect=_execute)
    db.commit = AsyncMock()
    return db


def activation_row():
    return types.SimpleNamespace(tid=TID, tstatus="active")


async def _bind_context(_db, tid):
    # bind_tenant without the database: the workspace the route's queries filter on (its finally unbinds).
    from app.platform.tenancy.context import current_tenant_id

    current_tenant_id.set(tid)


class AccountCodeTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        def no_db():
            raise ConnectionRefusedError("offline test")
        counter = patch.object(ratelimit, "_open_session", no_db)
        counter.start()
        self.addCleanup(counter.stop)
        ratelimit._degraded = True
        self.addCleanup(setattr, ratelimit, "_degraded", False)
        pa._code_hits.clear()
        pa._verify_hits.clear()
        self._saved_host = pp.settings.PUBLIC_SITE_HOST
        pp.settings.PUBLIC_SITE_HOST = HOST

    def tearDown(self):
        pp.settings.PUBLIC_SITE_HOST = self._saved_host

    async def _post(self, db, path, pairs, **kw):
        req = make_request(form=make_form(pairs), **kw)
        with patch(_ACTIVATION, AsyncMock(return_value=activation_row())), \
                patch('website_api.routers.public_accounts.bind_tenant', AsyncMock(side_effect=_bind_context)):
            fn = pa.account_code if path == "code" else pa.account_verify
            res = await fn("site", "account", req, db)
        return res

    async def test_on_a_shops_own_host_the_code_cookie_covers_its_clean_addresses(self):
        # The code step is drawn at /account there, which a cookie on /site/<slug> never reaches (M1-09a).
        pp.settings.PUBLIC_SITE_HOST = "{slug}-c.example"
        res = await self._post(db_scripted([types.SimpleNamespace(n=0), None]), "code",
                               [("phone", "01012345678")], host="site-c.example")
        cookie = res.headers["set-cookie"]
        self.assertTrue(cookie.startswith("mizan_acode_site="), cookie)
        self.assertIn("Path=/;", cookie)

    async def test_host_mismatch_is_404_before_any_db_read(self):
        db = db_scripted([])
        with self.assertRaises(HTTPException) as caught:
            await self._post(db, "code", [("phone", "01012345678")], host="other.example")
        self.assertEqual(caught.exception.status_code, 404)
        db.execute.assert_not_called()

    async def test_foreign_origin_is_404(self):
        db = db_scripted([])
        with self.assertRaises(HTTPException) as caught:
            await self._post(db, "code", [("phone", "01012345678")], origin="https://evil.example")
        self.assertEqual(caught.exception.status_code, 404)
        db.execute.assert_not_called()

    async def test_honeypot_answers_the_same_redirect_and_stores_nothing(self):
        db = db_scripted([])
        res = await self._post(db, "code", [("phone", "01012345678"), ("website", "spam")])
        self.assertEqual(res.status_code, 303)
        self.assertIn("account=back", res.headers["location"])
        db.execute.assert_not_called()

    async def test_duplicate_keys_are_refused(self):
        db = db_scripted([])
        with self.assertRaises(HTTPException) as caught:
            await self._post(db, "code", [("phone", "01012345678"), ("phone", "01012345678")])
        self.assertEqual(caught.exception.status_code, 400)

    async def test_a_number_the_country_refuses_says_so_and_stores_nothing(self):
        # E1-03: the workspace's country profile decides; the form then says what to write.
        for typed in ("abc", "+447911123456", "00966512345678", "0223456789"):
            db = db_scripted([])
            res = await self._post(db, "code", [("phone", typed)])
            self.assertEqual(res.status_code, 303, typed)
            self.assertIn("account=phone", res.headers["location"], typed)
            db.execute.assert_not_called()

    async def test_every_way_of_writing_an_egyptian_mobile_is_one_account(self):
        for typed in ("01012345678", "+20 101 234 5678", "00201012345678", "٠١٠١٢٣٤٥٦٧٨"):
            db = db_scripted([types.SimpleNamespace(n=0), None])
            await self._post(db, "code", [("phone", typed)])
            stored = [params for _stmt, params in (c.args for c in db.execute.await_args_list)
                      if isinstance(params, dict) and "p" in params]
            self.assertTrue(stored, typed)
            self.assertEqual({p["p"] for p in stored}, {"+201012345678"}, typed)

    async def test_a_valid_request_stores_a_hashed_six_digit_code(self):
        recent = types.SimpleNamespace(n=0)
        db = db_scripted([recent, None])
        res = await self._post(db, "code", [("phone", "01012345678")])
        self.assertEqual(res.status_code, 303)
        self.assertIn("account=sent", res.headers["location"])
        insert = db.execute.await_args_list[-1].args[1]
        self.assertEqual(insert["p"], "+201012345678")
        self.assertRegex(insert["plain"], r"^[0-9]{6}$")
        self.assertEqual(insert["h"], hashlib.sha256(
            (insert["s"] + ":" + insert["plain"]).encode("ascii")).hexdigest())
        db.commit.assert_awaited()

    async def test_the_code_step_learns_which_code_from_a_short_lived_cookie(self):
        # sf9 trial: the code step says where the code went. The cookie names the code row only (no
        # number, no code), lives as long as the code and is scoped to the site's pages.
        db = db_scripted([types.SimpleNamespace(n=0), None])
        res = await self._post(db, "code", [("phone", "01012345678")])
        insert = next(c.args[1] for c in db.execute.await_args_list
                      if "INSERT INTO site_customer_codes" in c.args[0].text)
        cookie = res.headers["set-cookie"]
        self.assertTrue(cookie.startswith(f"mizan_acode_site={insert['id']};"), cookie)
        self.assertIn(f"Max-Age={pa._CODE_TTL_SECONDS}", cookie)
        self.assertIn("Path=/site/site;", cookie)
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=lax", cookie)
        self.assertNotIn("1012345678", cookie)
        self.assertNotIn(insert["plain"], cookie)

    async def test_a_repeat_inside_the_cooldown_stores_nothing(self):
        db = db_scripted([types.SimpleNamespace(n=1), types.SimpleNamespace(id=1)])
        res = await self._post(db, "code", [("phone", "01012345678")])
        self.assertIn("account=wait", res.headers["location"])  # the code step, which says so
        self.assertEqual(db.execute.await_count, 2)
        db.commit.assert_not_awaited()
        self.assertNotIn("set-cookie", res.headers)

    async def test_a_phone_over_its_daily_allowance_stores_nothing(self):
        db = db_scripted([types.SimpleNamespace(n=pa._PHONE_DAILY_MAX, wait=7200)])
        with self.assertRaises(limits.TooMany) as caught:
            await self._post(db, "code", [("phone", "01012345678")])
        self.assertEqual(caught.exception.headers, {"Retry-After": "7200"})
        self.assertEqual(db.execute.await_count, 1)

    async def test_an_address_over_its_code_limit_is_refused(self):
        db = db_scripted([])
        for _ in range(pa._ACTION_LIMITS["code"]):
            await self._post(db, "code", [("phone", "01012345678")])
        with self.assertRaises(limits.TooMany) as caught:
            await self._post(db, "code", [("phone", "01012345678")])
        self.assertEqual((caught.exception.slug, caught.exception.page_path), ("site", "account"))
        self.assertLessEqual(caught.exception.wait, pa._ACTION_WINDOW_SECONDS)
        # Each action counts alone: the same address still verifies.
        res = await self._post(db, "verify", [("phone", "01012345678"), ("code", "12ab")])
        self.assertIn("account=bad", res.headers["location"])

    async def test_the_shared_counter_denies_without_reading_the_database(self):
        db = db_scripted([])
        shared = AsyncMock(return_value=False)
        with patch.object(ratelimit, "allow", shared):
            with self.assertRaises(limits.TooMany):
                await self._post(db, "code", [("phone", "01012345678")])
        key, window, limit = shared.await_args.args[:3]
        self.assertEqual(key, f"account:code:203.0.113.10:{HOST}:site")
        self.assertEqual((window, limit), (300, 20))
        db.execute.assert_not_called()


class CodeDeliveryTests(unittest.IsolatedAsyncioTestCase):
    """D5 wiring: the row is written as the merchant-visible fallback, and a
    sender that carries the code takes the plaintext copy away. A sender that is
    down changes nothing and never fails the visitor's request."""

    def setUp(self):
        def no_db():
            raise ConnectionRefusedError("offline test")
        counter = patch.object(ratelimit, "_open_session", no_db)
        counter.start()
        self.addCleanup(counter.stop)
        ratelimit._degraded = True
        self.addCleanup(setattr, ratelimit, "_degraded", False)
        pa._code_hits.clear()
        pa._verify_hits.clear()
        self._saved_host = pp.settings.PUBLIC_SITE_HOST
        pp.settings.PUBLIC_SITE_HOST = HOST

    def tearDown(self):
        pp.settings.PUBLIC_SITE_HOST = self._saved_host

    async def _post(self, db, blind=None):
        req = make_request(form=make_form([("phone", "01012345678")]))

        async def _bind(_db, _tid, blind=blind):
            if blind is not None:
                blind.unblind()

        with patch(_ACTIVATION, AsyncMock(return_value=activation_row())), \
                patch('website_api.routers.public_accounts.bind_tenant', AsyncMock(side_effect=_bind)):
            return await pa.account_code("site", "account", req, db)

    async def test_a_carrying_sender_clears_the_plaintext_copy(self):
        db = db_scripted([types.SimpleNamespace(n=0), None])
        sent = {}

        class StubSender:
            channel = "whatsapp"

            async def deliver(self, *, phone_e164, code, site_name):
                sent.update(phone=phone_e164, code=code, site=site_name)
                return types.SimpleNamespace(channel="whatsapp", delivered=True, reason="")

        # The session goes blind at the commit (BlindAtCommit): the update that
        # takes the plaintext away runs after it, so the code has to bind the
        # tenant again first or the copy stays.
        blind = BlindAtCommit(db)
        with patch.object(pa, "build_code_sender", return_value=StubSender()):
            res = await self._post(db, blind=blind)
        self.assertEqual(res.status_code, 303)
        self.assertIn("account=sent", res.headers["location"])
        self.assertEqual(blind.violations, [])
        self.assertEqual(sent["phone"], "+201012345678")
        self.assertEqual(sent["site"], HOST)
        update = db.execute.await_args_list[-1].args
        self.assertIn("code_plain = NULL", update[0].text)
        self.assertEqual(update[1]["via"], "whatsapp")
        insert = next(call.args for call in db.execute.await_args_list
                      if "INSERT INTO site_customer_codes" in call.args[0].text)
        self.assertEqual(insert[1]["id"], update[1]["id"])
        self.assertEqual(insert[1]["plain"], sent["code"])

    async def test_a_down_sender_leaves_the_panel_copy_in_place(self):
        db = db_scripted([types.SimpleNamespace(n=0), None])

        class DownSender:
            channel = "merchant_visible"

            async def deliver(self, *, phone_e164, code, site_name):
                return types.SimpleNamespace(channel="merchant_visible", delivered=False,
                                             reason="whatsapp session disconnected")

        with patch.object(pa, "build_code_sender", return_value=DownSender()):
            res = await self._post(db)
        self.assertEqual(res.status_code, 303)
        self.assertIn("account=sent", res.headers["location"])
        # The request's own writes (daily window, cooldown, retire, insert) and
        # nothing after them: no sent_via update, so the panel still has the code.
        self.assertEqual(db.execute.await_count, 4)
        self.assertIn("INSERT INTO site_customer_codes",
                      db.execute.await_args_list[-1].args[0].text)


class AccountVerifyTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        def no_db():
            raise ConnectionRefusedError("offline test")
        counter = patch.object(ratelimit, "_open_session", no_db)
        counter.start()
        self.addCleanup(counter.stop)
        ratelimit._degraded = True
        self.addCleanup(setattr, ratelimit, "_degraded", False)
        pa._code_hits.clear()
        pa._verify_hits.clear()
        self._saved_host = pp.settings.PUBLIC_SITE_HOST
        pp.settings.PUBLIC_SITE_HOST = HOST

    def tearDown(self):
        pp.settings.PUBLIC_SITE_HOST = self._saved_host

    async def _post(self, db, pairs, **kw):
        req = make_request(form=make_form(pairs), **kw)
        with patch(_ACTIVATION, AsyncMock(return_value=activation_row())), \
                patch('website_api.routers.public_accounts.bind_tenant', AsyncMock(side_effect=_bind_context)):
            return await pa.account_verify("site", "account", req, db)

    def _pending(self, code="123456", attempts=0):
        salt = "deadbeefdeadbeef"
        return types.SimpleNamespace(
            id=uuid.uuid4(), attempts=attempts, code_salt=salt,
            code_hash=hashlib.sha256((salt + ":" + code).encode("ascii")).hexdigest())

    async def test_the_verify_window_is_a_shared_day_per_phone(self):
        db = db_scripted([self._pending()])
        # First call is the address's verify window in the shared gate, second is the
        # per-phone verification window this test pins.
        shared = AsyncMock(side_effect=[True, False])
        with patch.object(ratelimit, "allow", shared):
            with self.assertRaises(limits.TooMany) as caught:
                await self._post(db, [("phone", "01012345678"), ("code", "123456")])
        self.assertLessEqual(caught.exception.wait, 24 * 60 * 60)
        db.execute.assert_not_called()  # refused before anything about the number is read
        self.assertTrue(shared.await_args_list[0].args[0].startswith("account:verify:"))
        key, window, limit = shared.await_args_list[1].args[:3]
        self.assertEqual(key, f"verify:{HOST}:site:+201012345678")
        self.assertEqual((window, limit), (24 * 60 * 60, 30))

    async def test_a_malformed_code_is_uniform(self):
        db = db_scripted([])
        res = await self._post(db, [("phone", "01012345678"), ("code", "12ab")])
        self.assertIn("account=bad", res.headers["location"])
        db.execute.assert_not_called()

    async def test_no_pending_code_answers_bad_without_writing(self):
        db = db_scripted([None])
        res = await self._post(db, [("phone", "01012345678"), ("code", "123456")])
        self.assertIn("account=bad", res.headers["location"])
        self.assertEqual(db.execute.await_count, 1)
        db.commit.assert_not_awaited()

    async def test_a_wrong_code_counts_an_attempt(self):
        db = db_scripted([self._pending()])
        res = await self._post(db, [("phone", "01012345678"), ("code", "999999")])
        self.assertIn("account=bad", res.headers["location"])
        update = db.execute.await_args_list[-1]
        self.assertIn("attempts = attempts + 1", update.args[0].text)
        self.assertEqual(update.args[1]["cap"], pa._CODE_ATTEMPTS)
        db.commit.assert_awaited()

    async def test_a_correct_code_uses_it_and_creates_the_customer(self):
        pending = self._pending()
        db = db_scripted([pending, None, None, None])
        res = await self._post(db, [("phone", "01012345678"), ("code", "123456")])
        self.assertIn("account=ok", res.headers["location"])
        used = db.execute.await_args_list[1]
        self.assertIn("code_plain = NULL", used.args[0].text)
        inserted = next(call for call in db.execute.await_args_list
                        if "INSERT INTO site_customers" in call.args[0].text)
        self.assertEqual(inserted.args[1]["p"], "+201012345678")
        # The session row is the last write, in the same transaction.
        self.assertIn("INSERT INTO site_customer_sessions",
                      db.execute.await_args_list[-1].args[0].text)
        db.commit.assert_awaited()

    async def test_a_correct_code_claims_this_customers_past_guest_orders(self):
        # D7: signing in links the guest orders whose phone is this number, and
        # only the ones no customer holds yet.
        pending = self._pending()
        db = db_scripted([pending, None, None, None])
        res = await self._post(db, [("phone", "01012345678"), ("code", "123456")])
        self.assertIn("account=ok", res.headers["location"])
        claim = next(call for call in db.execute.await_args_list
                     if "UPDATE storefront_orders" in call.args[0].text)
        self.assertIn("customer_id IS NULL", claim.args[0].text)
        self.assertEqual(claim.args[1]["digits"], "1012345678")
        self.assertIsNotNone(claim.args[1]["c"])
        # The claim commits with the session, in the same transaction.
        db.commit.assert_awaited()

    async def test_an_existing_customer_is_touched_not_duplicated(self):
        pending = self._pending()
        db = db_scripted([pending, None, types.SimpleNamespace(id=uuid.uuid4())])
        res = await self._post(db, [("phone", "01012345678"), ("code", "123456")])
        self.assertIn("account=ok", res.headers["location"])
        touched = next(call for call in db.execute.await_args_list
                       if "UPDATE site_customers" in call.args[0].text)
        self.assertIsNotNone(touched)


class SessionTests(unittest.IsolatedAsyncioTestCase):
    """D4: a verified code signs the visitor in (hashed token in the database,
    opaque token in an HttpOnly cookie scoped to the site), and sign-out deletes
    the row and clears the cookie."""

    def setUp(self):
        def no_db():
            raise ConnectionRefusedError("offline test")
        counter = patch.object(ratelimit, "_open_session", no_db)
        counter.start()
        self.addCleanup(counter.stop)
        ratelimit._degraded = True
        self.addCleanup(setattr, ratelimit, "_degraded", False)
        pa._code_hits.clear()
        pa._verify_hits.clear()
        self._saved_host = pp.settings.PUBLIC_SITE_HOST
        pp.settings.PUBLIC_SITE_HOST = HOST

    def tearDown(self):
        pp.settings.PUBLIC_SITE_HOST = self._saved_host

    def _pending(self):
        salt = "abcdef0123456789"
        return types.SimpleNamespace(
            id=uuid.uuid4(), code_salt=salt,
            code_hash=hashlib.sha256((salt + ":123456").encode("ascii")).hexdigest(),
            attempts=0)

    async def _post(self, db, path, pairs, **kw):
        req = make_request(form=make_form(pairs), **kw)
        with patch(_ACTIVATION, AsyncMock(return_value=activation_row())), \
                patch('website_api.routers.public_accounts.bind_tenant', AsyncMock(side_effect=_bind_context)):
            fn = {"code": pa.account_code, "verify": pa.account_verify,
                  "signout": pa.account_signout}[path]
            return await fn("site", "account", req, db)

    async def test_a_verified_code_sets_a_hashed_session_and_a_scoped_cookie(self):
        db = db_scripted([self._pending(), None, None])
        res = await self._post(db, "verify", [("phone", "01012345678"), ("code", "123456")])
        self.assertIn("account=ok", res.headers["location"])
        session = next(call for call in db.execute.await_args_list
                       if "INSERT INTO site_customer_sessions" in call.args[0].text)
        self.assertRegex(session.args[1]["h"], r"^[0-9a-f]{64}$")
        self.assertEqual(session.args[1]["ttl"], pa._SESSION_TTL_SECONDS)
        cookies = res.headers.getlist("set-cookie")
        cookie = next(v for v in cookies if v.startswith("mizan_acct_site=") and "Max-Age=0" not in v)
        self.assertIn("HttpOnly", cookie)
        # The browser sends it on the pages (/site/<slug>/...) and on every write the visitor
        # posts (/account/..., /cart/...): a cookie on /<slug>, then on /site/<slug>, reached
        # neither the sign-out nor the address book, the wishlist or a signed-in checkout.
        path = cookie.split("Path=", 1)[1].split(";", 1)[0]
        for route in ("/site/site/account", "/account/site/account/signout", "/account/site/account/delete",
                      "/account/site/account/address/save", "/account/site/account/wishlist/add",
                      "/cart/site/cart/add", "/cart/site/checkout/checkout"):
            self.assertTrue(route.startswith(path), (route, path))
        self.assertEqual(path, "/")
        # The code is used: its cookie goes, and so does a session copy an earlier release left on
        # the site's pages.
        for name in ("mizan_acode_site=", "mizan_acct_site="):
            self.assertTrue(any(v.startswith(name) and "Max-Age=0" in v and "Path=/site/site" in v for v in cookies),
                            (name, cookies))
        self.assertIn("SameSite=lax", cookie)
        self.assertIn(f"Max-Age={pa._SESSION_TTL_SECONDS}", cookie)
        # The cookie value is the token whose hash the row keeps.
        token = cookie.split("mizan_acct_site=", 1)[1].split(";", 1)[0]
        self.assertEqual(pa._token_hash(token), session.args[1]["h"])

    async def test_signout_deletes_the_row_and_clears_the_cookie(self):
        db = db_scripted([None])
        token = "a-token-value"
        res = await self._post(db, "signout", [], cookies={"mizan_acct_site": token})
        self.assertIn("account=out", res.headers["location"])
        delete = next(call for call in db.execute.await_args_list
                      if "DELETE FROM site_customer_sessions" in call.args[0].text)
        self.assertEqual(delete.args[1]["h"], hashlib.sha256(token.encode("utf-8")).hexdigest())
        # Both copies go: the session cookie on / and one an earlier release set on the pages.
        cleared = [v for v in res.headers.getlist("set-cookie") if v.startswith("mizan_acct_site=") and "Max-Age=0" in v]
        self.assertEqual(sorted(v.split("Path=", 1)[1].split(";", 1)[0] for v in cleared), ["/", "/site/site"])

    async def test_no_limit_refuses_signing_out(self):
        # sf12 trial: the sixth action in five minutes was a sign-out, and the visitor stayed signed in.
        with patch.object(ratelimit, "allow", AsyncMock(return_value=False)) as counted:
            res = await self._post(db_scripted([None]), "signout", [], cookies={"mizan_acct_site": "t"})
        self.assertIn("account=out", res.headers["location"])
        counted.assert_not_called()

    async def test_signout_without_a_cookie_answers_the_same_and_deletes_nothing(self):
        db = db_scripted([None])
        res = await self._post(db, "signout", [])
        self.assertIn("account=out", res.headers["location"])
        self.assertFalse([call for call in db.execute.await_args_list
                          if "DELETE FROM site_customer_sessions" in call.args[0].text])
        db.commit.assert_not_awaited()


if __name__ == '__main__':
    unittest.main()


class CodeSentTests(unittest.IsolatedAsyncioTestCase):
    """sf9 trial: the code step reads the code row its cookie names, in this workspace, while the
    code lives, and says whether WhatsApp carried it or the shop passes it on from its list."""

    def request(self, value):
        return types.SimpleNamespace(cookies={} if value is None else {"mizan_acode_site": value})

    async def read(self, value, row):
        db = db_scripted([row])
        got = await pp._code_sent(db, self.request(value), "site", types.SimpleNamespace(tid=TID, country="EG"))
        return got, db

    async def test_without_a_cookie_or_with_a_made_up_one_nothing_is_read(self):
        for value in (None, "", "not-a-uuid", "../x"):
            got, db = await self.read(value, None)
            self.assertIsNone(got)
            db.execute.assert_not_called()

    async def test_the_code_row_in_this_workspace_while_it_lives(self):
        code_id = uuid.uuid4()
        row = types.SimpleNamespace(phone_e164="+201012345678", sent_via="whatsapp", can_resend=False)
        got, db = await self.read(str(code_id), row)
        self.assertEqual(got, {"phone": "+201012345678", "masked": "+20 101 \u2022\u2022\u2022 \u2022\u202278",
                               "via": "whatsapp", "minutes": 5, "resend_after": 60, "can_resend": False})
        statement, params = db.execute.await_args.args
        self.assertIn("tenant_id = :t AND id = :id AND used_at IS NULL AND expires_at > now()", statement.text)
        self.assertEqual((params["t"], params["id"], params["cool"]), (TID, code_id, pa._RESEND_COOLDOWN_SECONDS))

    async def test_a_code_no_sender_carried_is_the_shops_to_pass_on(self):
        row = types.SimpleNamespace(phone_e164="+201012345678", sent_via="merchant_visible", can_resend=True)
        got, _ = await self.read(str(uuid.uuid4()), row)
        self.assertEqual((got["via"], got["can_resend"]), ("shop", True))

    async def test_a_used_or_expired_code_says_nothing(self):
        got, _ = await self.read(str(uuid.uuid4()), None)
        self.assertIsNone(got)


class AccountDeleteTests(unittest.IsolatedAsyncioTestCase):
    """A visitor deletes their own account: only by the confirmation step's POST (confirm=yes), only
    the account their session cookie names, in this site's workspace; then they are signed out."""

    setUp = SessionTests.setUp
    tearDown = SessionTests.tearDown

    async def _post(self, pairs, visitor, counts=None):
        req = make_request(form=make_form(pairs), cookies={"mizan_acct_site": "tok", "mizan_acode_site": "x"})
        deleter = AsyncMock(return_value=counts)
        audit = AsyncMock()
        db = db_scripted([])
        with patch(_ACTIVATION, AsyncMock(return_value=activation_row())), \
                patch('website_api.routers.public_accounts.bind_tenant', AsyncMock(side_effect=_bind_context)), \
                patch.object(pa, "_visitor", AsyncMock(return_value=visitor)), \
                patch("app.platform.site.customer_delete.delete_customer", deleter), \
                patch("app.platform.audit.service.log", audit):
            res = await pa.account_delete("site", "account", req, db)
        return res, deleter, audit, db

    async def test_without_yes_nothing_is_deleted(self):
        visitor = {"customer_id": uuid.uuid4()}
        for pairs in ([("website", "")], [("confirm", "no"), ("website", "")],
                      [("confirm", "yes"), ("website", "bot")],            # the honeypot
                      [("confirm", "yes"), ("customer", "x"), ("website", "")]):  # no other key
            res, deleter, _audit, db = await self._post(pairs, visitor)
            deleter.assert_not_awaited()
            db.commit.assert_not_awaited()
            self.assertIn("account=back", res.headers["location"])

    async def test_yes_deletes_the_sessions_own_account_and_signs_out(self):
        customer = uuid.uuid4()
        counts = {"sessions": 1, "addresses": 0, "wishlist": 0, "codes": 0, "orders_unlinked": 2, "carts_unlinked": 1}
        res, deleter, audit, db = await self._post([("confirm", "yes"), ("website", "")],
                                                   {"customer_id": customer}, counts)
        deleter.assert_awaited_once()
        self.assertEqual(deleter.await_args.args[1:], (TID, customer))
        db.commit.assert_awaited()
        self.assertIn("account=deleted", res.headers["location"])
        cookies = res.headers.getlist("set-cookie")
        for name, path in (("mizan_acct_site=", "/"), ("mizan_acct_site=", "/site/site"), ("mizan_acode_site=", "/site/site")):
            self.assertTrue(any(v.startswith(name) and "Max-Age=0" in v and f"Path={path};" in v + ";" for v in cookies),
                            (name, path, cookies))
        # The audit line: the account's id and the counts, no phone or name.
        self.assertEqual(audit.await_args.args[1:3], ("site_customer", "delete"))
        self.assertEqual(audit.await_args.args[5:7], (customer, counts))

    async def test_without_a_session_it_answers_like_signing_out(self):
        res, deleter, _audit, _db = await self._post([("confirm", "yes"), ("website", "")], None)
        deleter.assert_not_awaited()
        self.assertIn("account=out", res.headers["location"])
