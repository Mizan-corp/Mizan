"""Visitor form submissions (contact-form V1): POST /forms/{slug}/{page}/{node}.

Pins: host/slug/node strictly validated (404, no DB read); honeypot answers a
fake success and stores nothing; the node id must resolve to a form block in
the page's own published tree; posted keys must be exactly the fields that
block had enabled; payloads are length-capped and email/message required; a
real submission is stored and answered with a 303 back to the page.
DB is mocked like test_public_item_routes.py.
"""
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

from app.platform.tenancy.context import current_tenant_id
from website_api import ratelimit
from website_api.routers import public_forms as pf
from website_api.routers import public_pages as pp

TID = uuid.UUID("a1b975ac-32ac-4813-9b35-e43069616c5f")
PAGE_ID = uuid.UUID("c3d186ce-54ce-6035-b756-e64189827e71")
HOST = "sites.example"

FORM_TREE = {
    "id": "n_root1", "type": "section", "settings": {"desktop": {}}, "content": {},
    "children": [{
        "id": "n_cols01", "type": "columns", "settings": {"desktop": {}}, "content": {},
        "children": [{
            "id": "n_col001", "type": "column", "settings": {}, "content": {},
            "children": [{
                "id": "n_form01", "type": "form",
                "settings": {"desktop": {"visible": True, "field_name": True, "field_phone": False}},
                "content": {"en": {"title": "Contact us"}},
            }],
        }],
    }],
}



def _offline_counter(case):
    """No database counter: the in-memory limit answers (the fail-open path)."""
    def _no_db():
        raise ConnectionRefusedError("offline test")
    patcher = patch.object(ratelimit, "_open_session", _no_db)
    patcher.start()
    case.addCleanup(patcher.stop)
    ratelimit._degraded = True  # already logged: keeps the offline run quiet
    case.addCleanup(setattr, ratelimit, "_degraded", False)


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
                                 stream=lambda: _stream())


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


def activation_row():
    return MagicMock(tid=TID, tstatus="active", allow_data=False, activation_theme={})


def page_row(tree=FORM_TREE):
    return MagicMock(id=PAGE_ID, published_tree=tree)


def ok_script(tree=FORM_TREE):
    # Bypass on, activation, bypass off, bind, page (same shape as
    # test_public_item_routes.ok_script).
    return [None, activation_row(), None, None, page_row(tree)]


GOOD_FORM = make_form([("name", "Ammar"), ("email", "ammar@example.com"),
                       ("message", "hello"), ("website", "")])


class PublicFormTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        _offline_counter(self)
        pf._form_hits.clear()
        self._saved_host = pp.settings.PUBLIC_SITE_HOST
        pp.settings.PUBLIC_SITE_HOST = HOST

    def tearDown(self):
        pp.settings.PUBLIC_SITE_HOST = self._saved_host

    async def test_bad_host_slug_and_node_id_are_generic_404_without_db(self):
        db = AsyncMock()
        for slug, path, node in (("Bad_Slug", "contact", "n_form01"), ("site", "x" * 81, "n_form01"),
                                 ("site", "contact", "not-a-node"), ("site", "contact", 'n_bad"x')):
            with self.assertRaises(pf.HTTPException) as cm:
                await pf.submit_form(slug, path, node, make_request(form=GOOD_FORM), db)
            self.assertEqual(cm.exception.status_code, 404, (slug, path, node))
        db.execute.assert_not_called()

    async def test_honeypot_gets_fake_success_and_stores_nothing(self):
        db = AsyncMock()
        res = await pf.submit_form("site", "contact", "n_form01",
                                   make_request(form={**GOOD_FORM, "website": "http://spam"}), db)
        self.assertEqual(res.status_code, 303)
        self.assertEqual(res.headers["location"], "/site/site/contact?form_sent=n_form01#mz-f-n_form01-sent")
        db.execute.assert_not_called()
        db.add.assert_not_called()

    async def test_successful_submission_is_stored_and_redirects(self):
        db = db_scripted(ok_script())
        res = await pf.submit_form("site", "contact", "n_form01",
                                   make_request(form=GOOD_FORM, query={"lang": "en"}), db)
        self.assertEqual(res.status_code, 303)
        self.assertEqual(res.headers["location"], "/site/site/contact?form_sent=n_form01&lang=en#mz-f-n_form01-sent")
        self.assertEqual(db.add.call_count, 1)
        stored = db.add.call_args.args[0]
        self.assertEqual(stored.page_id, PAGE_ID)
        self.assertEqual(stored.block_id, "n_form01")
        self.assertEqual(stored.payload,
                         {"name": "Ammar", "email": "ammar@example.com", "message": "hello"})
        db.commit.assert_awaited()

    async def test_the_kit_contact_form_asks_for_an_optional_phone_and_stores_it(self):
        # The Simple Studio kit's own contact page: the form shows «رقم الموبايل», optional,
        # and the number the visitor leaves is stored with the message (the Website tab
        # shows it with a WhatsApp link). Leaving it empty is still a valid message.
        import re
        from app.platform.site.render import render_page
        from app.platform.site.simple import kit
        from app.platform.site.simple.site_kit import site_kit

        answers = {"name": {"ar": "وريا", "en": "Wirya"}, "whatsapp": "01067790350",
                   "logo": {"kind": "name", "style": "cairo"},
                   "colors": {"primary": "#B3412A", "dark": "#2B1712", "background": "#FBEDE8",
                              "card": "#FFFFFF", "foreground": "#1A1A1A"},
                   "languages": ["ar", "en"], "activity": "retail",
                   "sells": {"products": False, "services": False, "track": False, "accounts": False}}
        pages, _ = kit.build_pages(answers, site_kit("retail"), {"has_inventory": False, "has_helpdesk": False,
                                                                 "categories": []})
        tree = next(p["tree"] for p in pages if p["role"] == "contact")
        form = pf._find_form(tree, kit.node_id("contact", "form/form"))
        self.assertIsNotNone(form)
        self.assertEqual(pf._enabled_fields(form), ["name", "email", "phone", "message"])

        html = render_page(tree, "ar", form_action_base="/forms/site/contact")
        phone = re.search(r'<label class="mz-form-label" for="([^"]+)">رقم الموبايل</label>'
                          r'(<input[^>]*>)', html)
        self.assertIsNotNone(phone, "the Arabic contact form has a phone field")
        self.assertIn('name="phone"', phone.group(2))
        self.assertNotIn("required", phone.group(2))
        self.assertIn(">Phone<", render_page(tree, "en", form_action_base="/forms/site/contact"))

        for sent, kept in (("0100 123 4567", "0100 123 4567"), ("", "")):
            pf._form_hits.clear()
            db = db_scripted(ok_script(tree))
            posted = make_form([("name", "منى"), ("email", "mona@example.com"), ("phone", sent),
                                ("message", "عايزة أسأل عن تصليح لابتوب"), ("website", "")])
            res = await pf.submit_form("site", "contact", form["id"],
                                       make_request(form=posted, query={"lang": "ar"}), db)
            self.assertEqual(res.status_code, 303)
            self.assertEqual(db.add.call_args.args[0].payload,
                             {"name": "منى", "email": "mona@example.com", "phone": kept,
                              "message": "عايزة أسأل عن تصليح لابتوب"})

    async def _post_phone_form(self, email, phone, settings=None, lang="ar"):
        settings = settings or {"visible": True, "field_name": True, "field_phone": True}
        node = FORM_TREE["children"][0]["children"][0]["children"][0]
        tree = {**FORM_TREE, "children": [{**FORM_TREE["children"][0], "children": [{
            **FORM_TREE["children"][0]["children"][0],
            "children": [{**node, "settings": {"desktop": settings}}]}]}]}
        pf._form_hits.clear()
        db = db_scripted(ok_script(tree))
        pairs = [("name", "منى")]
        if settings.get("field_email") is not False:
            pairs.append(("email", email))
        if settings.get("field_phone"):
            pairs.append(("phone", phone))
        pairs += [("message", "عايزة أسأل"), ("website", "")]
        res = await pf.submit_form("site", "contact", "n_form01",
                                   make_request(form=make_form(pairs), query={"lang": lang}), db)
        return res, db

    async def test_a_phone_form_takes_the_phone_alone_or_the_email_alone(self):
        for email, phone in (("", "0100 123 4567"), ("", "٠١٠٠١٢٣٤٥٦٧"), ("mona@example.com", ""),
                             ("mona@example.com", "01001234567")):
            with self.subTest(email=email, phone=phone):
                res, db = await self._post_phone_form(email, phone)
                self.assertEqual(res.status_code, 303)
                self.assertIn("form_sent=n_form01", res.headers["location"])
                self.assertEqual(db.add.call_args.args[0].payload,
                                 {"name": "منى", "email": email, "phone": phone, "message": "عايزة أسأل"})
                db.commit.assert_awaited()

    async def test_a_phone_form_with_neither_goes_back_with_the_error(self):
        for email, phone, lang in (("", "", "ar"), ("  ", "   ", "en")):
            with self.subTest(email=email, phone=phone):
                res, db = await self._post_phone_form(email, phone, lang=lang)
                self.assertEqual(res.status_code, 303)
                self.assertEqual(res.headers["location"],
                                 f"/site/site/contact?form_error=n_form01&lang={lang}#mz-f-n_form01-email")
                db.add.assert_not_called()
                db.commit.assert_not_awaited()

    async def test_a_form_without_an_email_needs_the_phone(self):
        settings = {"visible": True, "layout": "inline", "field_name": True, "field_phone": True, "field_email": False}
        res, db = await self._post_phone_form("", " ", settings=settings)
        self.assertEqual(res.headers["location"], "/site/site/contact?form_error=n_form01&form_field=phone&lang=ar#mz-f-n_form01-phone")
        db.add.assert_not_called()
        res, db = await self._post_phone_form("", "0100 123 4567", settings=settings)
        self.assertIn("form_sent=n_form01", res.headers["location"])
        self.assertEqual(db.add.call_args.args[0].payload, {"name": "منى", "phone": "0100 123 4567", "message": "عايزة أسأل"})

    async def test_a_phone_nobody_can_call_goes_back_to_its_field(self):
        for email, phone in (("", "123"), ("", "no number"), ("", "010 1234 567"), ("mona@example.com", "123"), ("", "1" * 30)):
            with self.subTest(email=email, phone=phone):
                res, db = await self._post_phone_form(email, phone)
                self.assertEqual(res.status_code, 303)
                self.assertEqual(res.headers["location"], "/site/site/contact?form_error=n_form01&form_field=phone&lang=ar"
                                                          "#mz-f-n_form01-phone")
                db.add.assert_not_called()

    async def test_a_landline_or_a_number_from_abroad_can_be_called(self):
        for phone in ("02 2345 6789", "+966 50 123 4567", "0020 100 123 4567", "+44 20 7946 0018"):
            with self.subTest(phone=phone):
                res, db = await self._post_phone_form("", phone)
                self.assertIn("form_sent=n_form01", res.headers["location"])
                self.assertEqual(db.add.call_args.args[0].payload["phone"], phone)

    async def test_what_was_typed_comes_back_to_the_form_it_came_from(self):
        from app.platform.site.render import render_document
        from website_api import checkout_cookie

        res, _ = await self._post_phone_form("", "123")
        cookie = res.headers["set-cookie"]
        self.assertTrue(cookie.startswith(checkout_cookie.FORM + "="))
        self.assertIn("Path=/site/site/contact;", cookie)
        self.assertIn("HttpOnly", cookie)
        sent = types.SimpleNamespace(cookies={checkout_cookie.FORM: cookie.split("=", 1)[1].split(";")[0]})
        typed = checkout_cookie.read(sent, pf.TYPED_LIMITS, checkout_cookie.FORM)
        self.assertEqual(typed, {"node": "n_form01", "name": "منى", "phone": "123", "message": "عايزة أسأل"})

        form = {**FORM_TREE["children"][0]["children"][0]["children"][0],
                "settings": {"desktop": {"visible": True, "field_name": True, "field_phone": True}}}
        tree = {**FORM_TREE, "children": [{**FORM_TREE["children"][0], "children": [{**FORM_TREE["children"][0]["children"][0], "children": [form]}]}]}
        meta = {"titles": {"ar": "تواصل", "en": "Contact"}, "languages": ["ar", "en"], "default_language": "ar"}

        def draw(lang="ar", **said):
            return render_document(tree, meta, lang=lang, form_action_base="/forms/site/contact", **said)
        page = draw(form_error="n_form01", form_field="phone", form_typed=typed)
        self.assertIn('value="123"', page)
        self.assertIn(">عايزة أسأل</textarea>", page)
        self.assertRegex(page, r'aria-invalid="true" aria-describedby="mz-f-n_form01-phone-err"><p class="mz-form-error" '
                               r'id="mz-f-n_form01-phone-err" role="alert">اكتب رقم التليفون كامل')
        self.assertIn('class="mz-form-note"', page)  # the other rule was kept: it stays a hint
        self.assertIn("Enter the whole phone number", draw("en", form_error="n_form01", form_field="phone"))
        other = draw(form_error="n_form01", form_typed={**typed, "node": "n_other1"})
        self.assertNotIn('value="123"', other)
        self.assertNotIn("عايزة أسأل</textarea>", draw(form_typed=typed))

        res, _ = await self._post_phone_form("", "01001234567")
        self.assertIn(checkout_cookie.FORM + '="";', res.headers["set-cookie"])

    async def test_a_typed_email_still_has_to_be_an_email(self):
        with self.assertRaises(pf.HTTPException) as cm:
            await self._post_phone_form("not-an-email", "01001234567")
        self.assertEqual(cm.exception.status_code, 400)

    async def test_a_form_without_a_phone_keeps_the_email_required(self):
        for settings in ({"visible": True, "field_name": True, "field_phone": False},
                         {"visible": True, "field_name": True}):
            with self.assertRaises(pf.HTTPException) as cm:
                await self._post_phone_form("", "", settings=settings)
            self.assertEqual(cm.exception.status_code, 400)

    async def test_unknown_node_id_is_404(self):
        db = db_scripted(ok_script())
        with self.assertRaises(pf.HTTPException) as cm:
            await pf.submit_form("site", "contact", "n_form99", make_request(form=GOOD_FORM), db)
        self.assertEqual(cm.exception.status_code, 404)

    async def test_node_that_is_not_a_form_is_404(self):
        tree = {"id": "n_root1", "type": "section", "settings": {"desktop": {}}, "content": {},
                "children": [{"id": "n_cols01", "type": "columns", "settings": {"desktop": {}}, "content": {},
                              "children": [{"id": "n_col001", "type": "column", "settings": {}, "content": {},
                                            "children": [{"id": "n_text01", "type": "text", "settings": {},
                                                          "content": {"en": {"html": "<p>hi</p>"}}}]}]}]}
        db = db_scripted(ok_script(tree))
        with self.assertRaises(pf.HTTPException) as cm:
            await pf.submit_form("site", "contact", "n_text01", make_request(form=GOOD_FORM), db)
        self.assertEqual(cm.exception.status_code, 404)

    async def test_extra_and_missing_keys_are_rejected(self):
        base = [("name", "Ammar"), ("email", "ammar@example.com"), ("message", "hello"), ("website", "")]
        variants = (base + [("subject", "hi")],
                    [(k, v) for k, v in base if k != "message"],
                    [(k, "" if k == "email" else v) for k, v in base],
                    [(k, "not-an-email" if k == "email" else v) for k, v in base])
        for form in (make_form(pairs) for pairs in variants):
            db = db_scripted(ok_script())
            pf._form_hits.clear()
            with self.assertRaises(pf.HTTPException) as cm:
                await pf.submit_form("site", "contact", "n_form01", make_request(form=form), db)
            self.assertEqual(cm.exception.status_code, 400, form)
            db.add.assert_not_called()

    async def test_disabled_fields_are_not_accepted(self):
        # field_name off in the tree: posting a name key is an exact-key mismatch.
        tree = {"id": "n_root1", "type": "section", "settings": {"desktop": {}}, "content": {},
                "children": [{"id": "n_cols01", "type": "columns", "settings": {"desktop": {}}, "content": {},
                              "children": [{"id": "n_col001", "type": "column", "settings": {}, "content": {},
                                            "children": [{"id": "n_form01", "type": "form",
                                                          "settings": {"desktop": {"visible": True, "field_name": False}},
                                                          "content": {"en": {}}}]}]}]}
        db = db_scripted(ok_script(tree))
        with self.assertRaises(pf.HTTPException) as cm:
            await pf.submit_form("site", "contact", "n_form01", make_request(form=GOOD_FORM), db)
        self.assertEqual(cm.exception.status_code, 400)
        db.add.assert_not_called()

    async def test_message_only_inline_form_is_stored(self):
        tree = {"id": "n_root1", "type": "section", "settings": {"desktop": {}}, "content": {},
                "children": [{"id": "n_cols01", "type": "columns", "settings": {"desktop": {}}, "content": {},
                              "children": [{"id": "n_col001", "type": "column", "settings": {}, "content": {},
                                            "children": [{"id": "n_form01", "type": "form",
                                                          "settings": {"desktop": {"visible": True, "layout": "inline", "field_email": False}},
                                                          "content": {"en": {}}}]}]}]}
        db = db_scripted(ok_script(tree))
        resp = await pf.submit_form("site", "contact", "n_form01",
                                    make_request(form=make_form([("message", "need a laptop"), ("website", "")])), db)
        self.assertEqual(resp.status_code, 303)
        self.assertEqual(db.add.call_args[0][0].payload, {"message": "need a laptop"})
        # an email key is refused when the block hides it
        db2 = db_scripted(ok_script(tree))
        with self.assertRaises(pf.HTTPException):
            await pf.submit_form("site", "contact", "n_form01", make_request(form=GOOD_FORM), db2)

    async def test_rate_limit_locks_out_after_ten(self):
        db = db_scripted(ok_script())
        for _ in range(10):
            db2 = db_scripted(ok_script())
            await pf.submit_form("site", "contact", "n_form01", make_request(form=GOOD_FORM), db2)
        with self.assertRaises(pf.HTTPException) as cm:
            await pf.submit_form("site", "contact", "n_form01", make_request(form=GOOD_FORM), db)
        self.assertEqual(cm.exception.status_code, 429)
        db.execute.assert_not_called()

    async def test_cross_site_origin_is_refused_without_db(self):
        db = AsyncMock()
        for origin in ("https://evil.example", "https://sites.example.evil.example", "null"):
            with self.assertRaises(pf.HTTPException) as cm:
                await pf.submit_form("site", "contact", "n_form01",
                                     make_request(form=GOOD_FORM, origin=origin), db)
            self.assertEqual(cm.exception.status_code, 404, origin)
        db.execute.assert_not_called()

    async def test_absent_origin_still_passes_the_gate(self):
        db = db_scripted(ok_script())
        res = await pf.submit_form("site", "contact", "n_form01",
                                   make_request(form=GOOD_FORM, origin=None), db)
        self.assertEqual(res.status_code, 303)
        self.assertEqual(db.add.call_count, 1)

    async def test_oversize_declared_length_is_refused_without_db(self):
        db = AsyncMock()
        with self.assertRaises(pf.HTTPException) as cm:
            await pf.submit_form("site", "contact", "n_form01",
                                 make_request(form=GOOD_FORM, content_length=str(16 * 1024 + 1)), db)
        self.assertEqual(cm.exception.status_code, 404)
        db.execute.assert_not_called()

    async def test_oversize_streamed_body_is_refused_without_a_header(self):
        # No Content-Length at all (chunked): the streamed bytes themselves are
        # capped, the form is never parsed and the DB is never touched.
        db = AsyncMock()
        req = make_request(form=GOOD_FORM, body_chunks=[b"x" * 8192, b"y" * 8192, b"z"])
        with self.assertRaises(pf.HTTPException) as cm:
            await pf.submit_form("site", "contact", "n_form01", req, db)
        self.assertEqual(cm.exception.status_code, 404)
        db.execute.assert_not_called()

    async def test_understated_content_length_does_not_defeat_the_cap(self):
        # The header claims 100 bytes; the stream delivers more than the cap.
        # The header is never trusted for the limit: the read itself stops it.
        db = AsyncMock()
        req = make_request(form=GOOD_FORM, content_length="100",
                           body_chunks=[b"x" * (16 * 1024 + 1)])
        with self.assertRaises(pf.HTTPException) as cm:
            await pf.submit_form("site", "contact", "n_form01", req, db)
        self.assertEqual(cm.exception.status_code, 404)
        db.execute.assert_not_called()

    async def test_duplicate_keys_are_rejected(self):
        duped = make_form([("name", "Ammar"), ("email", "a@b.co"), ("email", "c@d.co"),
                           ("message", "hello"), ("website", "")])
        db = db_scripted(ok_script())
        with self.assertRaises(pf.HTTPException) as cm:
            await pf.submit_form("site", "contact", "n_form01", make_request(form=duped), db)
        self.assertEqual(cm.exception.status_code, 400)
        db.add.assert_not_called()

    async def test_revoked_activation_is_404(self):
        # Disabling the page's activation (the owner's revoke) stops submissions
        # immediately: no row match, no write, one generic answer.
        db = db_scripted([None, None, None])  # bypass on, no enabled row, bypass off
        with self.assertRaises(pf.HTTPException) as cm:
            await pf.submit_form("site", "contact", "n_form01", make_request(form=GOOD_FORM), db)
        self.assertEqual(cm.exception.status_code, 404)
        db.add.assert_not_called()

    async def test_unpublished_page_is_404(self):
        db = db_scripted([None, activation_row(), None, None, None])  # page lookup misses
        with self.assertRaises(pf.HTTPException) as cm:
            await pf.submit_form("site", "contact", "n_form01", make_request(form=GOOD_FORM), db)
        self.assertEqual(cm.exception.status_code, 404)
        db.add.assert_not_called()

    async def test_real_starlette_request_round_trip(self):
        # The parsing path against a REAL Starlette Request (ASGI receive), not
        # the namespace fake: the capped read caches _body and request.form()
        # parses exactly what the stream delivered.
        from starlette.requests import Request

        def real_request(body: bytes, headers: dict):
            state = {"sent": False}

            async def receive():
                if not state["sent"]:
                    state["sent"] = True
                    return {"type": "http.request", "body": body, "more_body": False}
                return {"type": "http.disconnect"}

            scope = {"type": "http", "method": "POST", "path": "/forms/site/contact/n_form01",
                     "query_string": b"", "client": ("203.0.113.10", 0),
                     "headers": [(k.lower().encode(), v.encode()) for k, v in headers.items()]}
            return Request(scope, receive)

        body = b"name=Ammar&email=ammar%40example.com&message=hello&website="
        headers = {"host": HOST, "origin": f"https://{HOST}",
                   "content-type": "application/x-www-form-urlencoded"}
        db = db_scripted(ok_script())
        res = await pf.submit_form("site", "contact", "n_form01", real_request(body, headers), db)
        self.assertEqual(res.status_code, 303)
        stored = db.add.call_args.args[0]
        self.assertEqual(stored.payload,
                         {"name": "Ammar", "email": "ammar@example.com", "message": "hello"})

        # No Content-Length header at all, body past the cap on the wire.
        big = b"name=Ammar&" + b"x" * (16 * 1024)
        headers.pop("content-length", None)
        db = AsyncMock()
        with self.assertRaises(pf.HTTPException) as cm:
            await pf.submit_form("site", "contact", "n_form01", real_request(big, headers), db)
        self.assertEqual(cm.exception.status_code, 404)
        db.execute.assert_not_called()

    async def test_tenant_context_is_cleared_afterwards(self):
        db = db_scripted(ok_script())
        await pf.submit_form("site", "contact", "n_form01", make_request(form=GOOD_FORM), db)
        self.assertIsNone(current_tenant_id.get())


if __name__ == "__main__":
    unittest.main()


class PublicFormMiddlewareTests(unittest.IsolatedAsyncioTestCase):
    """The anonymous submission route through the REAL middleware stack.

    Pins the narrow CSRF exemption: exactly POST /forms/{slug}/{page}/{node}
    passes without a double-submit token (native browser forms cannot echo it),
    while the attacker-Origin rejection stays in the route (before any DB read)
    and the authenticated admin inbox path remains fully CSRF-protected.
    """

    def _app(self, db):
        from fastapi import FastAPI
        from app.db.base import get_db
        from app.middleware import add_csrf_middleware

        app = FastAPI()
        add_csrf_middleware(app)
        app.include_router(pf.router)

        async def _db():
            yield db

        app.dependency_overrides[get_db] = _db
        return app

    def setUp(self):
        _offline_counter(self)
        pf._form_hits.clear()
        self._saved_host = pp.settings.PUBLIC_SITE_HOST
        pp.settings.PUBLIC_SITE_HOST = HOST

    def tearDown(self):
        pp.settings.PUBLIC_SITE_HOST = self._saved_host

    async def _post(self, app, origin="default", path="/forms/site/contact/n_form01"):
        import httpx
        headers = {"host": HOST}
        if origin == "default":
            headers["origin"] = f"https://{HOST}"
        elif origin is not None:
            headers["origin"] = origin
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url=f"https://{HOST}") as c:
            return await c.post(path, headers=headers,
                                data={"name": "Ammar", "email": "ammar@example.com",
                                      "message": "hello", "website": ""},
                                follow_redirects=False)

    async def test_same_origin_native_post_passes_middleware_and_stores(self):
        db = db_scripted(ok_script())
        res = await self._post(self._app(db))
        self.assertEqual(res.status_code, 303)
        self.assertEqual(db.add.call_count, 1)

    async def test_attacker_origin_rejected_by_route_before_db(self):
        # No proxy laundering: the hostile Origin reaches the route verbatim.
        db = db_scripted(ok_script())
        res = await self._post(self._app(db), origin="https://evil.example")
        self.assertEqual(res.status_code, 404)
        db.execute.assert_not_called()
        db.add.assert_not_called()

    async def test_malformed_origin_is_safe_404(self):
        db = db_scripted(ok_script())
        res = await self._post(self._app(db), origin="://nonsense")
        self.assertEqual(res.status_code, 404)
        db.add.assert_not_called()

    async def test_absent_origin_still_served(self):
        # Justified for this anonymous-only route: curl and privacy-stripped
        # browsers send no Origin; they still face rate limit, honeypot and
        # exact-key validation, and a session cookie would authorize nothing.
        db = db_scripted(ok_script())
        res = await self._post(self._app(db), origin=None)
        self.assertEqual(res.status_code, 303)

    async def test_wrong_shape_post_stays_csrf_protected(self):
        # Same prefix family but not the exact anonymous route shape.
        db = db_scripted(ok_script())
        res = await self._post(self._app(db), path="/forms/site/contact")
        self.assertEqual(res.status_code, 403)
        self.assertIn("CSRF", res.json()["detail"])

    async def test_admin_inbox_mark_read_stays_csrf_protected(self):
        # The authenticated submissions inbox must never inherit the exemption:
        # a cookie-session POST there without the token 403s in the middleware
        # (before routing, so no mount needed to prove the boundary).
        db = db_scripted(ok_script())
        res = await self._post(self._app(db), path="/site/forms/submissions/abc/read")
        self.assertEqual(res.status_code, 403)
        self.assertIn("CSRF", res.json()["detail"])
