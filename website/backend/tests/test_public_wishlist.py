"""Visitor wishlist writes: POST /account/{slug}/{page}/wishlist/(add|remove).

Pins the D9 boundary: the same host/Origin/honeypot/uniform-redirect boundary as
the other visitor writes, the customer id from the session cookie, the product
having to be exposable through the consent-checked reader the cart uses, and a
cap on the list. DB is mocked like test_public_addresses.py.
"""

import os
import sys
import types
import unittest
import uuid
from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi import HTTPException

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
os.environ.setdefault('PUBLIC_SITE_HOST', 'sites.example')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'system' / 'core' / 'backend'))

from website_api import ratelimit
from website_api.routers import public_accounts as pa
from website_api.routers import public_pages as pp

TID = uuid.UUID("a1b975ac-32ac-4813-9b35-e43069616c5f")
CID = uuid.UUID("2f2b1c1e-9d1a-4f0a-9d3f-7a0b6a2f9c11")
PRODUCT = "3f2b1c1e-9d1a-4f0a-9d3f-7a0b6a2f9c11"
HOST = "sites.example"
_ACTIVATION = 'website_api.routers.public_accounts._activation'
_BIND = 'website_api.routers.public_accounts.bind_tenant'
_VISITOR = 'website_api.routers.public_accounts.read_visitor'
_EXPOSABLE = 'website_api.routers.public_accounts.exposable_name'


class FakeForm(dict):
    def multi_items(self):
        return list(self._items)


def make_form(pairs):
    form = FakeForm(pairs)
    form._items = list(pairs)
    return form


def make_request(host=HOST, ip="203.0.113.10", form=None, origin="default",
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
                                 query_params={}, form=_form,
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
        return out

    db.execute = AsyncMock(side_effect=_execute)
    db.commit = AsyncMock()
    return db


def activation_row():
    return types.SimpleNamespace(tid=TID, tstatus="active")


def visitor_row():
    return ({"customer_id": CID, "phone_e164": "+201012345678", "name": None}, False)


class WishlistWriteTests(unittest.IsolatedAsyncioTestCase):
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

    async def _post(self, db, path, pairs, visitor=True, exposable="Chosen product", **kw):
        req = make_request(form=make_form(pairs),
                           cookies={"mizan_acct_site": "tok"} if visitor else {}, **kw)
        fn = {"add": pa.account_wishlist_add, "remove": pa.account_wishlist_remove}[path]
        with patch(_ACTIVATION, AsyncMock(return_value=activation_row())), \
                patch(_BIND, AsyncMock()), \
                patch(_VISITOR, AsyncMock(return_value=visitor_row() if visitor else (None, False))), \
                patch(_EXPOSABLE, AsyncMock(return_value=exposable)):
            return await fn("site", "account", req, db)

    async def test_host_mismatch_is_404_before_any_db_read(self):
        db = db_scripted([])
        with self.assertRaises(HTTPException) as caught:
            await self._post(db, "add", [("product", PRODUCT)], host="other.example")
        self.assertEqual(caught.exception.status_code, 404)
        db.execute.assert_not_called()

    async def test_honeypot_writes_nothing(self):
        db = db_scripted([])
        res = await self._post(db, "add", [("product", PRODUCT), ("website", "spam")])
        self.assertIn("account=back", res.headers["location"])
        db.execute.assert_not_called()

    async def test_no_session_writes_nothing(self):
        db = db_scripted([])
        res = await self._post(db, "add", [("product", PRODUCT)], visitor=False)
        self.assertIn("account=wish_out", res.headers["location"])
        db.execute.assert_not_called()

    async def test_a_malformed_product_never_reaches_the_database(self):
        db = db_scripted([])
        res = await self._post(db, "add", [("product", "not-a-uuid")])
        self.assertIn("account=wish_bad", res.headers["location"])
        db.execute.assert_not_called()

    async def test_an_unexposable_product_is_saved_nowhere(self):
        db = db_scripted([])
        res = await self._post(db, "add", [("product", PRODUCT)], exposable=None)
        self.assertIn("account=wish_bad", res.headers["location"])
        db.execute.assert_not_called()

    async def test_a_save_is_idempotent_and_scoped_to_the_cookie_customer(self):
        db = db_scripted([types.SimpleNamespace(n=2), None])
        res = await self._post(db, "add", [("product", PRODUCT)])
        self.assertIn("account=wish_ok", res.headers["location"])
        insert = db.execute.await_args_list[-1]
        self.assertIn("INSERT INTO site_customer_wishlist_items", insert.args[0].text)
        self.assertIn("ON CONFLICT DO NOTHING", insert.args[0].text)
        self.assertEqual(insert.args[1]["c"], CID)
        self.assertEqual(str(insert.args[1]["p"]), PRODUCT)
        db.commit.assert_awaited()

    async def test_the_cap_refuses_a_new_save(self):
        db = db_scripted([types.SimpleNamespace(n=pa.WISHLIST_LIMIT)])
        res = await self._post(db, "add", [("product", PRODUCT)])
        self.assertIn("account=wish_full", res.headers["location"])
        self.assertEqual(db.execute.await_count, 1)

    async def test_remove_deletes_only_this_customers_row(self):
        db = db_scripted([None])
        res = await self._post(db, "remove", [("product", PRODUCT)])
        self.assertIn("account=wish_ok", res.headers["location"])
        delete = db.execute.await_args_list[0]
        self.assertIn("DELETE FROM site_customer_wishlist_items", delete.args[0].text)
        self.assertIn("customer_id = :c", delete.args[0].text)
        self.assertEqual(delete.args[1]["c"], CID)
        db.commit.assert_awaited()

    async def test_remove_without_a_session_writes_nothing(self):
        db = db_scripted([])
        res = await self._post(db, "remove", [("product", PRODUCT)], visitor=False)
        self.assertIn("account=wish_out", res.headers["location"])
        db.execute.assert_not_called()
