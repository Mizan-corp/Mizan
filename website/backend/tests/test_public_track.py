"""Visitor repair tracking: POST /track/{slug}/{page} (maintenance design D4).

Pins: host/slug strictly validated (404, no DB read); Origin allowlist; over-length body
404; honeypot, malformed code, short phone, duplicated or extra keys all get the SAME
303 as a wrong pair (?trn=1) and never touch the DB; the page must be published and
carry a maintenance_track block; wrong code and wrong phone are indistinguishable; a
correct pair (phone compared as digits, Arabic-Indic digits included) stores only the
token hash and redirects with ?tr=<token>; the 5/60s rate limit answers 429; consume_lookup is
single-use and returns exactly the public view (no name, phone or internal note);
cancelled requests show no step. DB is mocked like test_public_cart.py.
"""
import datetime
import hashlib
import types
import unittest
import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import os, sys
from pathlib import Path
os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
os.environ.setdefault('PUBLIC_SITE_HOST', 'sites.example')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'system' / 'core' / 'backend'))

from fastapi import HTTPException

from app.framework import stages as S
from app.framework import tracking
from app.models.registry import load_all_models
from website_api.routers import public_pages as pp
from website_api import ratelimit
from website_api.routers import public_track as pt

load_all_models()

TID = uuid.UUID("a1b975ac-32ac-4813-9b35-e43069616c5f")
HOST = "sites.example"
CODE = "MNT-0123ABCD"
PHONE = "0100 123-4567"
TREE = {"type": "page", "children": [{"type": "section", "children": [{"type": "maintenance_track", "id": "n1"}]}]}


class FakeForm(dict):
    def multi_items(self):
        return list(self._items)


def make_form(pairs):
    form = FakeForm(pairs)
    form._items = list(pairs)
    return form


def make_request(host=HOST, ip="203.0.113.10", form=None, query=None, origin="default",
                 content_length=None, body_chunks=()):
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
                                 stream=lambda: _stream(), cookies={})


def db_scripted(results):
    db = AsyncMock()
    items = iter(results)
    calls = []

    async def _exec(stmt, params=None):
        calls.append((str(stmt), params))
        r = MagicMock()
        r.first.return_value = next(items)
        return r

    db.execute.side_effect = _exec
    db.connection.return_value = AsyncMock()
    db.calls = calls
    return db


def with_repairs(case, on=True):
    """The workspace runs the repairs module (or not): its real tracker, without the module lookup."""
    found = [t for module_id, t in tracking._trackers() if module_id == "repairs"] if on else []
    patcher = patch.object(tracking, "trackers", AsyncMock(return_value=found))
    patcher.start()
    case.addCleanup(patcher.stop)


def activation_row():
    return MagicMock(tid=TID, tstatus="active", allow_data=False, activation_theme={})


def ok_script(req="default", tree=TREE):
    # Bypass on, activation, bypass off, bind (as test_public_cart.add_script), then the
    # page read, the request read and the token insert.
    if req == "default":
        req = types.SimpleNamespace(id=uuid.uuid4(), customer_phone="01001234567")
    page = types.SimpleNamespace(id=uuid.uuid4(), published_tree=tree)
    return [None, activation_row(), None, None, page, req, None]


def good_form(code=CODE, phone=PHONE):
    return make_form([("code", code), ("phone", phone), ("website", "")])


class TrackBoundaryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        def no_db():
            raise ConnectionRefusedError("offline test")
        counter = patch.object(ratelimit, "_open_session", no_db)
        counter.start()
        self.addCleanup(counter.stop)
        ratelimit._degraded = True
        self.addCleanup(setattr, ratelimit, "_degraded", False)
        pt._track_hits.clear()
        self._host, pp.settings.PUBLIC_SITE_HOST = getattr(pp.settings, "PUBLIC_SITE_HOST", None), HOST

    def tearDown(self):
        pp.settings.PUBLIC_SITE_HOST = self._host

    async def test_wrong_host_and_bad_slug_404_without_db(self):
        for req, slug in ((make_request(host="evil.example"), "s"), (make_request(), "bad slug!")):
            db = db_scripted([])
            with self.assertRaises(HTTPException) as ctx:
                await pt.track_lookup(slug, "p", req, db=db)
            self.assertEqual(ctx.exception.status_code, 404)
            self.assertEqual(db.calls, [])

    async def test_foreign_origin_and_huge_body_404(self):
        for req in (make_request(origin="https://evil.example"), make_request(content_length="99999"),
                    make_request(body_chunks=[b"x" * 3000])):
            with self.assertRaises(HTTPException) as ctx:
                await pt.track_lookup("s", "p", req, db=db_scripted([]))
            self.assertEqual(ctx.exception.status_code, 404)

    async def test_malformed_posts_get_the_not_found_redirect_without_db(self):
        cases = [
            make_form([("code", CODE), ("phone", PHONE), ("website", "bot")]),          # honeypot
            make_form([("code", "nope"), ("phone", PHONE)]),                              # bad code
            make_form([("code", CODE), ("phone", "12")]),                                 # short phone
            make_form([("code", CODE), ("phone", PHONE), ("extra", "1")]),                # extra key
            make_form([("code", CODE), ("code", CODE), ("phone", PHONE)]),                # duplicate
            make_form([("code", CODE)]),                                                  # missing phone
        ]
        for form in cases:
            pt._track_hits.clear()
            db = db_scripted([])
            out = await pt.track_lookup("s", "p", make_request(form=form), db=db)
            self.assertEqual(out.status_code, 303)
            self.assertEqual(out.headers["location"], "/site/s/p?trn=1")
            self.assertEqual(db.calls, [])

    async def test_unpublished_or_blockless_page_404(self):
        for tree in (None, {"type": "page", "children": [{"type": "form"}]}):
            pt._track_hits.clear()
            script = ok_script(tree=tree)
            if tree is None:
                script[4] = None
            with self.assertRaises(HTTPException) as ctx:
                await pt.track_lookup("s", "p", make_request(form=good_form()), db=db_scripted(script))
            self.assertEqual(ctx.exception.status_code, 404)

    async def test_rate_limit_429s_the_sixth_post(self):
        for _ in range(5):
            await pt.track_lookup("s", "p", make_request(form=make_form([])), db=db_scripted([]))
        with self.assertRaises(HTTPException) as ctx:
            await pt.track_lookup("s", "p", make_request(form=make_form([])), db=db_scripted([]))
        self.assertEqual(ctx.exception.status_code, 429)


    async def test_the_shared_counter_denies_without_reading_the_database(self):
        shared = AsyncMock(return_value=False)
        with patch.object(ratelimit, "allow", shared):
            with self.assertRaises(HTTPException) as ctx:
                await pt.track_lookup("s", "p", make_request(form=make_form([])),
                                      db=db_scripted([]))
        self.assertEqual(ctx.exception.status_code, 429)
        key, window, limit = shared.await_args.args[:3]
        self.assertEqual(key, "track:203.0.113.10:sites.example:s")
        self.assertEqual((window, limit), (pt._TRACK_RATE_WINDOW_SECONDS,
                                           pt._TRACK_RATE_MAX_REQUESTS))


class TrackLookupTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        def no_db():
            raise ConnectionRefusedError("offline test")
        counter = patch.object(ratelimit, "_open_session", no_db)
        counter.start()
        self.addCleanup(counter.stop)
        ratelimit._degraded = True
        self.addCleanup(setattr, ratelimit, "_degraded", False)
        pt._track_hits.clear()
        with_repairs(self)
        self._host, pp.settings.PUBLIC_SITE_HOST = getattr(pp.settings, "PUBLIC_SITE_HOST", None), HOST

    def tearDown(self):
        pp.settings.PUBLIC_SITE_HOST = self._host

    async def test_correct_pair_stores_only_the_hash_and_redirects_with_token(self):
        db = db_scripted(ok_script())
        out = await pt.track_lookup("s", "p", make_request(form=good_form(code=" mnt-0123abcd ")), db=db)
        self.assertEqual(out.status_code, 303)
        loc = out.headers["location"]
        self.assertTrue(loc.startswith("/site/s/p?tr="))
        token = loc.split("tr=")[1]
        self.assertRegex(token, r"^[A-Za-z0-9_-]{43}$")
        insert_sql, params = db.calls[-1]
        self.assertIn("INSERT INTO site_track_tokens", insert_sql)
        self.assertEqual(params["h"], hashlib.sha256(token.encode()).hexdigest())
        self.assertNotIn(token, str(params.values()).replace(params["h"], ""))
        self.assertNotIn("0123ABCD", loc)
        db.commit.assert_awaited_once()

    async def test_arabic_indic_phone_digits_match(self):
        db = db_scripted(ok_script())
        out = await pt.track_lookup("s", "p", make_request(form=good_form(phone="٠١٠٠١٢٣٤٥٦٧")), db=db)
        self.assertIn("tr=", out.headers["location"])

    async def test_wrong_phone_and_unknown_code_are_indistinguishable(self):
        wrong_phone = await pt.track_lookup(
            "s", "p", make_request(form=good_form(phone="01009999999")), db=db_scripted(ok_script()))
        pt._track_hits.clear()
        unknown = await pt.track_lookup(
            "s", "p", make_request(form=good_form()), db=db_scripted(ok_script(req=None)))
        self.assertEqual(wrong_phone.status_code, unknown.status_code)
        self.assertEqual(wrong_phone.headers["location"], unknown.headers["location"])
        self.assertEqual(unknown.headers["location"], "/site/s/p?trn=1")

    async def test_a_shop_without_repairs_answers_the_same_and_reads_no_ticket(self):
        with_repairs(self, on=False)
        db = db_scripted(ok_script())
        out = await pt.track_lookup("s", "p", make_request(form=good_form()), db=db)
        self.assertEqual(out.headers["location"], "/site/s/p?trn=1")
        self.assertFalse(any("repair_tickets" in sql or "INSERT" in sql for sql, _ in db.calls))

    async def test_lang_is_kept_and_failure_stores_nothing(self):
        db = db_scripted(ok_script(req=None))
        out = await pt.track_lookup("s", "p", make_request(form=good_form(), query={"lang": "ar"}), db=db)
        self.assertEqual(out.headers["location"], "/site/s/p?trn=1&lang=ar")
        db.commit.assert_not_called()
        self.assertFalse(any("INSERT" in sql for sql, _ in db.calls))


def run_stages(activity=None, **changes):
    """A workspace's repair ticket stages (app/framework/stages.py) without a database."""
    return [{**st, "hidden": not st["shown"], "declared": {"name": st["name"], "name_en": st["name_en"], "public": st["public"]},
             "changed": False, **changes.get(st["id"], {})} for st in S.declared("repair_ticket", activity)]


class ConsumeTests(unittest.IsolatedAsyncioTestCase):
    TOKEN = "t" * 43

    def setUp(self):
        self.stages = run_stages()
        patcher = patch.object(S, "stages_for", AsyncMock(side_effect=lambda *a, **k: self.stages))
        patcher.start()
        self.addCleanup(patcher.stop)
        with_repairs(self)
        # No price given and nothing paid: those are test_public_track_price_pg.py's and test_repairs_left_told.py's.
        for name in ("prices.current", "parts.paid_so_far"):
            none = patch(f"app.activities.general.modules.repairs.{name}", AsyncMock(return_value={}))
            none.start()
            self.addCleanup(none.stop)

    async def asyncSetUp(self):
        from app.platform.tenancy.context import current_tenant_id

        self._bound = current_tenant_id.set(uuid.uuid4())  # the page binds the site's workspace first

    async def asyncTearDown(self):
        from app.platform.tenancy.context import current_tenant_id

        current_tenant_id.reset(self._bound)

    def req_row(self, **over):
        base = dict(tracking_code="MNT-7K3Q9X2M", stage="waiting_parts", cancelled_at=None, device_label="HP EliteBook",
                    public_note="بانتظار القطعة", warranty_days=None, warranty_until=None,
                    updated_at=datetime.datetime(2026, 12, 2, 15, 0, tzinfo=datetime.timezone.utc),
                    created_at=datetime.datetime(2026, 12, 1, tzinfo=datetime.timezone.utc))
        base.update(over)
        return types.SimpleNamespace(**base)

    async def test_the_last_update_is_the_day_it_was_in_the_shop(self):
        late = datetime.datetime(2026, 12, 2, 22, 30, tzinfo=datetime.timezone.utc)  # half past midnight in Cairo
        db = db_scripted([types.SimpleNamespace(record="repair_ticket", record_id=uuid.uuid4()), self.req_row(updated_at=late)])
        self.assertEqual((await pt.consume_lookup(db, self.TOKEN))["updated_on"], "2026-12-03")

    async def test_consume_returns_exactly_the_public_view(self):
        db = db_scripted([types.SimpleNamespace(record="repair_ticket", record_id=uuid.uuid4()), self.req_row()])
        view = await pt.consume_lookup(db, self.TOKEN)
        self.assertEqual(view, {"device_label": "HP EliteBook", "tracking_code": "MNT-7K3Q9X2M", "step_key": "waiting_parts",
                                "step_name": "بانتظار قطع غيار", "step_name_en": "Waiting for parts",
                                "step_position": 3, "step_total": 6,
                                "public_note": "بانتظار القطعة", "price": None, "branch": None, "paid": None, "warranty": None, "updated_on": "2026-12-02"})
        sql = db.calls[0][0]
        self.assertIn("used_at IS NULL", sql)
        self.assertIn("expires_at > now()", sql)
        # The read never selects name, phone or internal note. The code is the one the visitor
        # typed; it tells two devices apart on the result.
        read_sql = db.calls[1][0]
        for forbidden in ("customer_name", "customer_phone", "internal_note"):
            self.assertNotIn(forbidden, read_sql)

    async def test_spent_expired_or_unknown_token_is_none(self):
        db = db_scripted([None])
        self.assertIsNone(await pt.consume_lookup(db, self.TOKEN))
        self.assertEqual(len(db.calls), 1)

    async def test_a_token_opens_nothing_once_the_module_is_off(self):
        with_repairs(self, on=False)
        db = db_scripted([types.SimpleNamespace(record="repair_ticket", record_id=uuid.uuid4())])
        self.assertIsNone(await pt.consume_lookup(db, self.TOKEN))
        self.assertEqual(len(db.calls), 1)

    async def test_malformed_token_never_queries(self):
        for bad in (None, "", "short", "a" * 44, "a b" + "c" * 40, 123):
            db = db_scripted([])
            self.assertIsNone(await pt.consume_lookup(db, bad))
            self.assertEqual(db.calls, [])

    async def test_cancelled_request_shows_no_step(self):
        db = db_scripted([types.SimpleNamespace(record="repair_ticket", record_id=uuid.uuid4()),
                          self.req_row(stage="cancelled", cancelled_at=datetime.datetime(2026, 12, 2, tzinfo=datetime.timezone.utc))])
        view = await pt.consume_lookup(db, self.TOKEN)
        self.assertEqual((view["step_key"], view["step_name"]), ("cancelled", "ملغي"))
        self.assertIsNone(view["step_position"])

    async def test_the_shop_s_names_and_hidden_stages_are_what_the_visitor_reads(self):
        # Renamed in Settings › Stages: the visitor reads the new name.
        self.stages = run_stages(waiting_parts={"name": "مستنيين القطعة", "name_en": "Part on order"})
        view = await pt.consume_lookup(db_scripted([types.SimpleNamespace(record="repair_ticket", record_id=uuid.uuid4()), self.req_row()]), self.TOKEN)
        self.assertEqual((view["step_name"], view["step_name_en"], view["step_position"]), ("مستنيين القطعة", "Part on order", 3))
        # Kept from visitors: they read the step before it, and the rail has one step fewer.
        self.stages = run_stages(waiting_parts={"public": None})
        view = await pt.consume_lookup(db_scripted([types.SimpleNamespace(record="repair_ticket", record_id=uuid.uuid4()), self.req_row()]), self.TOKEN)
        self.assertEqual((view["step_key"], view["step_name"], view["step_position"], view["step_total"]),
                         ("diagnosis", "الفحص والتشخيص", 2, 5))

    async def test_an_activity_s_own_stages_name_the_step(self):
        # The electronics shop's quote, which waits on the customer: step 3 of 6.
        self.stages = run_stages("electronics")
        view = await pt.consume_lookup(db_scripted([types.SimpleNamespace(record="repair_ticket", record_id=uuid.uuid4()),
                                                    self.req_row(stage="quote_sent")]), self.TOKEN)
        self.assertEqual((view["step_key"], view["step_name_en"], view["step_position"], view["step_total"]),
                         ("quote_sent", "Waiting for your approval of the cost", 3, 6))

    async def test_empty_note_is_none(self):
        db = db_scripted([types.SimpleNamespace(record="repair_ticket", record_id=uuid.uuid4()), self.req_row(public_note="")])
        self.assertIsNone((await pt.consume_lookup(db, self.TOKEN))["public_note"])


if __name__ == "__main__":
    unittest.main()
