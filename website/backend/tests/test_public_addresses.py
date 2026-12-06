"""Visitor addresses: POST /account/{slug}/{page}/address/(save|delete|default).

Pins the storefront-accounts address boundary (docs/storefront-accounts-design.md
D8): the same host/Origin/honeypot/uniform-redirect boundary as the code routes,
the customer id always coming from the session cookie rather than the form, the
ten-address cap, one default that moves rather than multiplies, and a delete of
the default handing the marker to the oldest address left. DB is mocked like
test_public_accounts.py.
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
HOST = "sites.example"
_ACTIVATION = 'website_api.routers.public_accounts._activation'
_BIND = 'website_api.routers.public_accounts.bind_tenant'
_VISITOR = 'website_api.routers.public_accounts.read_visitor'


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


ADDRESS = [("label", "Home"), ("recipient", "Ammar"), ("phone", "01012345678"),
           ("address", "12 Nile street, Suez")]


class AddressSaveTests(unittest.IsolatedAsyncioTestCase):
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

    async def _post(self, db, path, pairs, visitor=True, **kw):
        req = make_request(form=make_form(pairs),
                           cookies={"mizan_acct_site": "tok"} if visitor else {}, **kw)
        fn = {"save": pa.account_address_save, "delete": pa.account_address_delete,
              "default": pa.account_address_default}[path]
        with patch(_ACTIVATION, AsyncMock(return_value=activation_row())), \
                patch(_BIND, AsyncMock()), \
                patch(_VISITOR, AsyncMock(return_value=visitor_row() if visitor else (None, False))):
            return await fn("site", "account", req, db)

    async def test_host_mismatch_is_404_before_any_db_read(self):
        db = db_scripted([])
        with self.assertRaises(HTTPException) as caught:
            await self._post(db, "save", ADDRESS, host="other.example")
        self.assertEqual(caught.exception.status_code, 404)
        db.execute.assert_not_called()

    async def test_foreign_origin_is_404(self):
        db = db_scripted([])
        with self.assertRaises(HTTPException) as caught:
            await self._post(db, "save", ADDRESS, origin="https://evil.example")
        self.assertEqual(caught.exception.status_code, 404)
        db.execute.assert_not_called()

    async def test_honeypot_answers_the_same_redirect_and_writes_nothing(self):
        db = db_scripted([])
        res = await self._post(db, "save", ADDRESS + [("website", "spam")])
        self.assertIn("account=back", res.headers["location"])
        db.execute.assert_not_called()

    async def test_an_unknown_key_is_refused(self):
        db = db_scripted([])
        res = await self._post(db, "save", ADDRESS + [("is_default", "true")])
        self.assertIn("account=back", res.headers["location"])
        db.execute.assert_not_called()

    async def test_no_session_writes_nothing(self):
        db = db_scripted([])
        res = await self._post(db, "save", ADDRESS, visitor=False)
        self.assertIn("account=addr_out", res.headers["location"])
        db.execute.assert_not_called()

    async def test_an_unusable_phone_or_empty_field_writes_nothing(self):
        db = db_scripted([])
        res = await self._post(db, "save", [("label", "Home"), ("recipient", "Ammar"),
                                           ("phone", "not-a-number"), ("address", "12 Nile")])
        self.assertIn("account=addr_bad", res.headers["location"])
        db.execute.assert_not_called()

    async def test_the_first_address_becomes_the_default(self):
        db = db_scripted([types.SimpleNamespace(n=0), None])
        res = await self._post(db, "save", ADDRESS)
        self.assertIn("account=addr_ok", res.headers["location"])
        insert = db.execute.await_args_list[-1]
        self.assertIn("INSERT INTO site_customer_addresses", insert.args[0].text)
        self.assertEqual(insert.args[1]["d"], True)
        self.assertEqual(insert.args[1]["c"], CID)
        self.assertEqual(insert.args[1]["p"], "+201012345678")
        db.commit.assert_awaited()

    async def test_a_later_address_is_not_the_default(self):
        db = db_scripted([types.SimpleNamespace(n=2), None])
        res = await self._post(db, "save", ADDRESS)
        self.assertIn("account=addr_ok", res.headers["location"])
        self.assertEqual(db.execute.await_args_list[-1].args[1]["d"], False)

    async def test_the_eleventh_address_is_refused_by_the_cap(self):
        db = db_scripted([types.SimpleNamespace(n=pa._ADDRESS_MAX)])
        res = await self._post(db, "save", ADDRESS)
        self.assertIn("account=addr_full", res.headers["location"])
        self.assertEqual(db.execute.await_count, 1)
        db.commit.assert_awaited()

    async def test_an_edit_only_touches_an_address_this_customer_owns(self):
        target = uuid.uuid4()
        db = db_scripted([types.SimpleNamespace(id=target)])
        res = await self._post(db, "save", ADDRESS + [("id", str(target))])
        self.assertIn("account=addr_ok", res.headers["location"])
        update = db.execute.await_args_list[-1]
        self.assertIn("WHERE id = :id AND customer_id = :c", update.args[0].text)
        self.assertEqual(update.args[1]["c"], CID)

    async def test_an_edit_of_someone_elses_address_answers_bad(self):
        db = db_scripted([None])
        res = await self._post(db, "save", ADDRESS + [("id", str(uuid.uuid4()))])
        self.assertIn("account=addr_bad", res.headers["location"])
        db.commit.assert_awaited()

    async def test_a_malformed_id_never_reaches_the_database(self):
        db = db_scripted([])
        res = await self._post(db, "save", ADDRESS + [("id", "not-a-uuid")])
        self.assertIn("account=addr_bad", res.headers["location"])
        db.execute.assert_not_called()


class AddressDeleteAndDefaultTests(unittest.IsolatedAsyncioTestCase):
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

    async def _post(self, db, path, pairs, visitor=True, **kw):
        req = make_request(form=make_form(pairs),
                           cookies={"mizan_acct_site": "tok"} if visitor else {}, **kw)
        fn = {"save": pa.account_address_save, "delete": pa.account_address_delete,
              "default": pa.account_address_default}[path]
        with patch(_ACTIVATION, AsyncMock(return_value=activation_row())), \
                patch(_BIND, AsyncMock()), \
                patch(_VISITOR, AsyncMock(return_value=visitor_row() if visitor else (None, False))):
            return await fn("site", "account", req, db)

    async def test_delete_removes_only_this_customers_row(self):
        target = uuid.uuid4()
        db = db_scripted([types.SimpleNamespace(is_default=False)])
        res = await self._post(db, "delete", [("id", str(target))])
        self.assertIn("account=addr_ok", res.headers["location"])
        delete = db.execute.await_args_list[0]
        self.assertIn("DELETE FROM site_customer_addresses", delete.args[0].text)
        self.assertIn("customer_id = :c", delete.args[0].text)
        self.assertEqual(delete.args[1]["c"], CID)

    async def test_deleting_the_default_promotes_the_oldest_left(self):
        db = db_scripted([types.SimpleNamespace(is_default=True), None])
        res = await self._post(db, "delete", [("id", str(uuid.uuid4()))])
        self.assertIn("account=addr_ok", res.headers["location"])
        promote = db.execute.await_args_list[-1]
        self.assertIn("SET is_default = true", promote.args[0].text)
        self.assertIn("ORDER BY created_at", promote.args[0].text)

    async def test_deleting_a_plain_address_promotes_nothing(self):
        db = db_scripted([types.SimpleNamespace(is_default=False)])
        await self._post(db, "delete", [("id", str(uuid.uuid4()))])
        self.assertEqual(db.execute.await_count, 1)

    async def test_delete_without_a_session_writes_nothing(self):
        db = db_scripted([])
        res = await self._post(db, "delete", [("id", str(uuid.uuid4()))], visitor=False)
        self.assertIn("account=addr_out", res.headers["location"])
        db.execute.assert_not_called()

    async def test_default_clears_before_it_sets(self):
        target = uuid.uuid4()
        db = db_scripted([None, types.SimpleNamespace(id=target)])
        res = await self._post(db, "default", [("id", str(target))])
        self.assertIn("account=addr_ok", res.headers["location"])
        clear, set_default = db.execute.await_args_list[0], db.execute.await_args_list[-1]
        self.assertIn("SET is_default = false", clear.args[0].text)
        self.assertIn("SET is_default = true", set_default.args[0].text)
        self.assertEqual(set_default.args[1]["c"], CID)

    async def test_default_on_someone_elses_address_answers_bad(self):
        db = db_scripted([None, None])
        res = await self._post(db, "default", [("id", str(uuid.uuid4()))])
        self.assertIn("account=addr_bad", res.headers["location"])
