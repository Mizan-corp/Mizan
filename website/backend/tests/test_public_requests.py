"""Visitor service requests: POST /requests/{slug}/{page}/{node}.

Pins: host/slug/node strictly validated (404, no DB read); the honeypot answers a fake
success and stores nothing; the node must be a service_request block in the page's own
published tree; the site must have connected data on; posted keys are exactly name,
phone, service and note; the chosen service must be one the merchant published,
re-read through the Help Desk provider, never trusted from the body; a real request
becomes an enquiry and answers with a 303; the same phone asking again is the same
enquiry; and the rate limits close the route. DB, provider and enquiry service are
mocked like test_public_forms.py.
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

from app.framework.storefront_runtime import SourceUnavailable
from app.platform.tenancy.context import current_tenant_id
from website_api.routers import public_pages as pp
from website_api.routers import public_requests as pr
from website_api import ratelimit

TID = uuid.UUID("a1b975ac-32ac-4813-9b35-e43069616c5f")
PAGE_ID = uuid.UUID("c3d186ce-54ce-6035-b756-e64189827e71")
SERVICE = uuid.UUID("11111111-1111-4111-8111-111111111111")
OTHER = uuid.UUID("22222222-2222-4222-8222-222222222222")
HOST = "sites.example"
_PROVIDERS = 'app.activities.general.modules.helpdesk.storefront.provider.helpdesk_providers'
_MODULES = 'app.framework.activation.get_active_modules'
REF = "ENQ-0A1B2C3D4E"
_CREATE = 'app.activities.general.modules.helpdesk.enquiries.create_enquiry'


def tree(node_type="service_request"):
    return {
        "id": "n_root1", "type": "section", "settings": {"desktop": {}}, "content": {},
        "children": [{
            "id": "n_cols01", "type": "columns", "settings": {"desktop": {}}, "content": {},
            "children": [{
                "id": "n_col001", "type": "column", "settings": {}, "content": {},
                "children": [{"id": "n_req001", "type": node_type, "settings": {"desktop": {}},
                              "content": {"en": {}}}],
            }],
        }],
    }


class FakeForm(dict):
    def multi_items(self):
        return list(self._items)


def make_form(pairs):
    form = FakeForm(pairs)
    form._items = list(pairs)
    return form


def make_request(form=None, ip="203.0.113.10", host=HOST, origin="default", query=None,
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
                                 query_params=query or {}, form=_form, stream=lambda: _stream())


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


def script(node_type="service_request", allow_data=True):
    act = MagicMock(tid=TID, tstatus="active", allow_data=allow_data, activation_theme={})
    page = MagicMock(id=PAGE_ID, published_tree=tree(node_type))
    return [None, act, None, None, page]


def good_form(**over):
    values = {"name": "Mona", "phone": "0100 123 4567", "service": str(SERVICE),
              "note": "Tap leaks", "website": ""}
    values.update(over)
    return make_form(list(values.items()))


def provider(rows=None, error=None):
    async def _read(context, limit):
        if error is not None:
            raise error
        return rows if rows is not None else [{"item_key": str(SERVICE), "name": "Bathroom repair",
                                               "description": None, "starting_price": "350 EGP"}]
    return lambda db: (types.SimpleNamespace(read=_read),)


async def post(form, db=None, node="n_req001", *, rows=None, error=None, create=None, **req):
    db = db or db_scripted(script())
    create = create or AsyncMock(return_value=(types.SimpleNamespace(reference=REF), False))
    with patch(_PROVIDERS, provider(rows, error)), patch(_MODULES, AsyncMock(return_value=[])), \
            patch(_CREATE, create):
        res = await pr.submit_request("site", "home", node, make_request(form=form, **req), db)
    return res, db, create


class PublicRequestTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        # Offline: no database counter, so the in-memory limit answers (fail-open path).
        def _no_db():
            raise ConnectionRefusedError("offline test")
        patcher = patch.object(ratelimit, "_open_session", _no_db)
        patcher.start()
        self.addCleanup(patcher.stop)
        ratelimit._degraded = True  # already logged: keeps the offline run quiet
        self.addCleanup(setattr, ratelimit, "_degraded", False)
        pr._hits.clear()
        self._saved_host = pp.settings.PUBLIC_SITE_HOST
        pp.settings.PUBLIC_SITE_HOST = HOST

    def tearDown(self):
        pp.settings.PUBLIC_SITE_HOST = self._saved_host

    async def assert_status(self, code, form, **kw):
        with self.assertRaises(pr.HTTPException) as cm:
            _, _, create = await post(form, **kw)
        self.assertEqual(cm.exception.status_code, code)

    async def assert_form_error(self, form, field="", **kw):
        res, _, create = await post(form, **kw)
        self.assertEqual(res.status_code, 303)
        self.assertEqual(res.headers["location"], "/site/site/home?form_error=n_req001" + field)
        create.assert_not_awaited() if not kw.get("create") or kw["create"].await_count == 0 else None
        return res

    async def test_bad_host_slug_node_and_origin_are_404_without_db(self):
        db = AsyncMock()
        for slug, path, node, kw in (("Bad_Slug", "home", "n_req001", {}), ("site", "x" * 81, "n_req001", {}),
                                     ("site", "home", "not-a-node", {}),
                                     ("site", "home", "n_req001", {"host": "evil.example"}),
                                     ("site", "home", "n_req001", {"origin": "https://evil.example"})):
            with self.assertRaises(pr.HTTPException) as cm:
                await pr.submit_request(slug, path, node, make_request(form=good_form(), **kw), db)
            self.assertEqual(cm.exception.status_code, 404, (slug, path, node, kw))
        db.execute.assert_not_called()

    async def test_honeypot_gets_a_fake_success_and_stores_nothing(self):
        db = AsyncMock()
        create = AsyncMock()
        res, _, _ = await post(good_form(website="http://spam"), db=db, create=create)
        self.assertEqual(res.status_code, 303)
        self.assertEqual(res.headers["location"], "/site/site/home?form_sent=n_req001#mz-f-n_req001-sent")
        db.execute.assert_not_called()
        create.assert_not_awaited()

    async def test_only_a_new_enquiry_gets_its_reference_a_replay_gets_none(self):
        create = AsyncMock(return_value=(types.SimpleNamespace(reference=REF), False))
        res, _, _ = await post(good_form(), create=create)
        self.assertEqual(res.headers["location"], f"/site/site/home?form_sent=n_req001&ref={REF}#mz-f-n_req001-sent")
        pr._hits.clear()
        create = AsyncMock(return_value=(types.SimpleNamespace(reference=REF), True))
        res, _, _ = await post(good_form(), create=create)
        self.assertEqual(res.headers["location"], "/site/site/home?form_sent=n_req001#mz-f-n_req001-sent")
        self.assertNotIn(REF, res.headers["location"])

    async def test_a_request_becomes_an_enquiry_with_the_server_side_service_name(self):
        res, db, create = await post(good_form(), query={"lang": "en"})
        self.assertEqual(res.status_code, 303)
        self.assertEqual(res.headers["location"], f"/site/site/home?form_sent=n_req001&ref={REF}&lang=en#mz-f-n_req001-sent")
        create.assert_awaited_once()
        kwargs = create.await_args.kwargs
        self.assertEqual(kwargs["tenant_id"], TID)
        self.assertEqual(kwargs["offering_id"], SERVICE)
        self.assertEqual(kwargs["service_name"], "Bathroom repair")
        # The phone in the country profile's one shape (E1-03).
        self.assertEqual((kwargs["name"], kwargs["phone"], kwargs["note"]),
                         ("Mona", "+201001234567", "Tap leaks"))
        self.assertEqual((kwargs["page_id"], kwargs["block_id"], kwargs["source"]),
                         (PAGE_ID, "n_req001", "website"))
        self.assertNotIn("price", " ".join(kwargs))
        db.commit.assert_awaited()
        self.assertIsNone(current_tenant_id.get())

    async def test_the_service_name_is_stored_in_the_language_the_visitor_read(self):
        # A bilingual page: Arabic by default, English at ?lang=en. The provider answers in
        # the language it is asked for, as the real one does (name vs name_en).
        names = {"ar": "صيانة الكمبيوتر واللابتوب", "en": "Computer and laptop repair"}
        asked = []

        async def _read(context, limit):
            asked.append(context.language)
            return [{"item_key": str(SERVICE), "name": names[context.language],
                     "description": None, "starting_price": None}]

        for query, lang in (({"lang": "ar"}, "ar"), ({}, "ar"), ({"lang": "en"}, "en"),
                            ({"lang": "fr"}, "ar")):
            act = MagicMock(tid=TID, tstatus="active", allow_data=True, activation_theme={})
            page = MagicMock(id=PAGE_ID, titles={"ar": "الرئيسية", "en": "Home"},
                             published_tree=tree())
            db = db_scripted([None, act, None, None, page])
            create = AsyncMock(return_value=(types.SimpleNamespace(reference=REF), False))
            pr._hits.clear()
            with patch(_PROVIDERS, lambda db: (types.SimpleNamespace(read=_read),)), \
                    patch(_MODULES, AsyncMock(return_value=[])), patch(_CREATE, create):
                res = await pr.submit_request("site", "home", "n_req001",
                                              make_request(form=good_form(), query=query), db)
            self.assertEqual(res.status_code, 303)
            self.assertEqual(asked[-1], lang, query)
            kwargs = create.await_args.kwargs
            self.assertEqual(kwargs["service_name"], names[lang], query)
            self.assertEqual(kwargs["offering_id"], SERVICE)
        self.assertIn("titles", str(db.execute.await_args_list[-1].args[0]))

    async def test_a_replayed_enquiry_gets_the_same_success_page(self):
        create = AsyncMock(return_value=(MagicMock(), True))
        res, _, _ = await post(good_form(), create=create)
        self.assertEqual(res.status_code, 303)

    async def test_a_service_that_was_not_published_is_rejected(self):
        create = AsyncMock()
        await self.assert_form_error(good_form(service=str(OTHER)), create=create)
        create.assert_not_awaited()

    async def test_a_service_that_is_not_a_uuid_is_rejected(self):
        await self.assert_form_error(good_form(service="1; drop table"))

    async def test_extra_missing_and_duplicate_keys_are_rejected(self):
        base = [("name", "Mona"), ("phone", "0100 123 4567"), ("service", str(SERVICE)),
                ("note", ""), ("website", "")]
        variants = (base + [("price", "1")],
                    [(k, v) for k, v in base if k != "note"],
                    base + [("phone", "0100 999 9999")])
        for pairs in variants:
            pr._hits.clear()
            create = AsyncMock()
            await self.assert_status(400, make_form(pairs), create=create)
            create.assert_not_awaited()

    async def test_blank_name_blank_phone_and_over_long_fields_go_back_to_the_form(self):
        for over in ({"name": "  "}, {"name": "x" * 121}, {"note": "n" * 2001},
                     {"name": "  ", "phone": ""}):
            pr._hits.clear()
            await self.assert_form_error(good_form(**over))
        # A phone problem alone names itself: the form says what to write (E1-03).
        for over in ({"phone": ""}, {"phone": "1" * 41}):
            pr._hits.clear()
            await self.assert_form_error(good_form(**over), field="&form_field=phone")

    async def test_validate_only_answers_valid_and_stores_nothing(self):
        create = AsyncMock()
        res, db, _ = await post(good_form(validate_only="1"), create=create)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(json.loads(res.body),
                         {"valid": True, "errors": [], "service": "Bathroom repair"})
        create.assert_not_awaited()
        db.commit.assert_not_awaited()

    async def test_validate_only_lists_the_errors_a_real_submit_would_refuse(self):
        cases = (({"name": "  "}, {"field": "name", "error": "required"}),
                 ({"phone": ""}, {"field": "phone", "error": "required"}),
                 ({"note": "n" * 2001}, {"field": "note", "error": "too_long"}),
                 ({"service": "1; drop table"}, {"field": "service", "error": "invalid"}),
                 ({"service": str(OTHER)}, {"field": "service", "error": "unknown"}),
                 ({"phone": "12"}, {"field": "phone", "error": "invalid"}),
                 ({"phone": "+447911123456"}, {"field": "phone", "error": "invalid"}))
        for over, expected in cases:
            pr._hits.clear()
            create = AsyncMock()
            res, db, _ = await post(good_form(validate_only="true", **over), create=create)
            self.assertEqual(res.status_code, 200, over)
            body = json.loads(res.body)
            self.assertFalse(body["valid"], over)
            self.assertIn(expected, body["errors"], over)
            create.assert_not_awaited()
            db.commit.assert_not_awaited()

    async def test_validate_only_has_to_be_asked_for_with_a_value_it_knows(self):
        for value in ("0", "false", "yes", ""):
            pr._hits.clear()
            create = AsyncMock()
            await self.assert_status(400, good_form(validate_only=value), create=create)
            create.assert_not_awaited()

    async def test_a_number_the_country_refuses_goes_back_naming_the_phone(self):
        for typed in ("12", "+447911123456", "00966512345678", "0223456789"):
            pr._hits.clear()
            create = AsyncMock()
            res, _, _ = await post(good_form(phone=typed), create=create, query={"lang": "en"})
            self.assertEqual(res.headers["location"], "/site/site/home?form_error=n_req001&form_field=phone&lang=en")
            create.assert_not_awaited()

    async def test_every_way_of_writing_an_egyptian_mobile_is_one_number(self):
        for typed in ("01001234567", "+20 100 123 4567", "00201001234567", "٠١٠٠١٢٣٤٥٦٧"):
            pr._hits.clear()
            _, _, create = await post(good_form(phone=typed))
            self.assertEqual(create.await_args.kwargs["phone"], "+201001234567", typed)

    async def test_a_site_without_connected_data_cannot_take_requests(self):
        await self.assert_status(404, good_form(), db=db_scripted(script(allow_data=False)))

    async def test_a_node_that_is_not_a_service_request_block_is_404(self):
        await self.assert_status(404, good_form(), db=db_scripted(script(node_type="text")))

    async def test_an_unavailable_help_desk_source_is_404(self):
        await self.assert_status(404, good_form(), error=SourceUnavailable("off"))

    async def test_the_per_visitor_rate_limit_closes_the_route(self):
        for _ in range(pr._RATE_MAX_REQUESTS):
            await post(good_form(website="bot"))
        await self.assert_status(429, good_form(website="bot"))

    async def test_the_per_site_rate_limit_closes_the_route_across_addresses(self):
        for i in range(pr._TENANT_MAX_REQUESTS):
            await post(good_form(), ip=f"198.51.100.{i}")
        await self.assert_status(429, good_form(), ip="192.0.2.77")

    async def test_oversized_bodies_are_404(self):
        await self.assert_status(404, good_form(), content_length=str(pr._MAX_BODY_BYTES + 1))
        await self.assert_status(404, good_form(), body_chunks=(b"x" * (pr._MAX_BODY_BYTES + 1),))


if __name__ == "__main__":
    unittest.main()
