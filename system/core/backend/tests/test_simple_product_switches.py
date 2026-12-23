"""The Simple Studio's product switches (ADR-017 D3): P and C move together.

«يظهر في الموقع» writes the catalogue selection (P) and the v4 display policy (C) in lockstep,
adds the product's category and subcategory to P, drops inactive ids instead of refusing them,
holds the 200 cap, re-records an older C as v4 and aligns a C that drifted from P. The routes
answer 404 while the workspace is not flagged, 403 without both permissions and 409 for a stale
wording, and write one audit row per change.

Real parsers (the readers' own) over a mocked session; the live-database run of the same routes
is tests/test_simple_product_switches_pg.py.
"""
import asyncio
import json
import os
import sys
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.models.registry import load_all_models  # noqa: E402

load_all_models()
from fastapi import FastAPI, HTTPException  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.activities.general.modules.inventory.storefront import cards, provider  # noqa: E402
from app.activities.general.modules.inventory.storefront import simple as s  # noqa: E402
from app.db.base import get_db  # noqa: E402
from app.dependencies import get_current_user  # noqa: E402
from app.platform.settings.models import StoreSetting  # noqa: E402
from app.platform.site import simple_flag  # noqa: E402
from app.platform.tenancy.context import current_tenant_id  # noqa: E402

T = uuid.UUID('a1b975ac-32ac-4813-9b35-e43069616c5f')
A, B, C, Z, GONE = (uuid.UUID(f'00000000-0000-4000-8000-00000000000{i}') for i in range(1, 6))
CAT, SUB, CAT2 = (uuid.UUID(f'10000000-0000-4000-8000-00000000000{i}') for i in range(1, 4))
FILING = {A: (CAT, SUB), B: (CAT2, None), C: (None, None), Z: (CAT, None)}


def p_row(products=(), categories=()):
    return StoreSetting(tenant_id=T, key=provider.SETTING_KEY, value=json.dumps(
        {'schema': provider.SCHEMA, 'products': [str(x) for x in products],
         'categories': [str(x) for x in categories]}))


def c_row(schema=cards.SCHEMA_V5, products=(), show_price=False, show_image=False, currency=None, **v4):
    value = {'schema': schema, 'products': [str(x) for x in products], 'show_price': show_price,
             'show_image': show_image, 'currency': currency}
    if schema == cards.SCHEMA_V5:
        value['show_description'] = v4.get('show_description', False)
        value['show_availability'] = v4.get('show_availability', False)
    return StoreSetting(tenant_id=T, key=cards.SETTING_KEY, value=json.dumps(value))


def records(p=None, c=None):
    publication = provider.publication_ids(p.value if p else None)
    policy = cards.stored_policy(c.value if c else None)
    return s.Records(p, c, publication, policy, json.loads(c.value)['schema'] if c else None)


def filing(active):
    async def fake(_db, _tid, ids):
        return {x: FILING[x] for x in set(ids) if x in active}
    return fake


def run(coro):
    return asyncio.run(coro)


def plan(rec, active=(A, B, C, Z), **kw):
    with patch.object(s, 'active_filing', filing(set(active))):
        return run(s.plan_records(None, T, rec, **kw))


def readers_accept(result):
    """Both payloads parse with the readers the site runs."""
    provider.publication_ids(json.dumps(result.p_value))
    cards.card_policy(json.dumps(result.c_value), schema=cards.SCHEMA_V5)


class LockstepTests(unittest.TestCase):
    def test_switch_on_writes_both_lists_and_the_categories(self):
        result = plan(records(), changes=[(A, True)])
        readers_accept(result)
        self.assertEqual(result.p_value['products'], [str(A)])
        self.assertEqual(result.c_value['products'], [str(A)])
        self.assertEqual(result.p_value['categories'], [str(CAT), str(SUB)])
        self.assertEqual(result.categories_added, [CAT, SUB])
        self.assertEqual(result.changed, [A])

    def test_switch_off_removes_from_both_and_keeps_categories(self):
        rec = records(p_row([A, B], [CAT, SUB, CAT2]), c_row(products=[A, B]))
        result = plan(rec, changes=[(A, False)])
        self.assertEqual(result.p_value['products'], [str(B)])
        self.assertEqual(result.c_value['products'], [str(B)])
        self.assertEqual(result.p_value['categories'], [str(CAT), str(SUB), str(CAT2)])
        self.assertEqual(result.changed, [A])

    def test_unchanged_switches_are_reported(self):
        rec = records(p_row([A], [CAT, SUB]), c_row(products=[A]))
        result = plan(rec, changes=[(A, True), (B, False)])
        self.assertEqual(result.unchanged, [A, B])
        self.assertEqual(result.changed, [])
        self.assertEqual(result.categories_added, [])

    def test_product_without_category_adds_none(self):
        result = plan(records(), changes=[(C, True)])
        self.assertEqual(result.p_value['categories'], [])

    def test_inactive_ids_are_dropped_and_reported(self):
        rec = records(p_row([A, GONE]), c_row(products=[A, GONE]))
        result = plan(rec, changes=[(GONE, True), (B, True)])
        self.assertEqual(result.dropped_inactive, [GONE])
        self.assertEqual(result.p_value['products'], [str(A), str(B)])
        self.assertEqual(result.c_value['products'], [str(A), str(B)])
        self.assertIn(GONE, result.cleaned)

    def test_the_200_cap_holds(self):
        many = [uuid.UUID(int=i + 1000) for i in range(200)]
        rec = records(p_row(many), c_row(products=many))
        with self.assertRaises(HTTPException) as caught, \
                patch.object(s, 'active_filing', AsyncMock(return_value={x: (None, None) for x in [*many, A]})):
            run(s.plan_records(None, T, rec, changes=[(A, True)]))
        self.assertEqual(caught.exception.status_code, 422)
        self.assertEqual(caught.exception.detail, s.LIMIT_TEXT)

    def test_switching_off_at_the_cap_is_fine(self):
        many = [uuid.UUID(int=i + 1000) for i in range(200)]
        rec = records(p_row(many), c_row(products=many))
        with patch.object(s, 'active_filing', AsyncMock(return_value={x: (None, None) for x in many})):
            result = run(s.plan_records(None, T, rec, changes=[(many[0], False)]))
        self.assertEqual(len(result.on_site), 199)


class DisplayTests(unittest.TestCase):
    def test_first_switch_creates_c_with_prices_and_photos_off(self):
        result = plan(records(), changes=[(A, True)])
        c = result.c_value
        self.assertEqual((c['show_price'], c['show_image'], c['currency']), (False, False, None))
        self.assertEqual((c['show_description'], c['show_availability']), (True, True))
        self.assertEqual(c['schema'], cards.SCHEMA_V5)

    def test_prices_on_default_to_egp(self):
        result = plan(records(), show_prices=True, show_images=True)
        self.assertEqual(result.c_value['currency'], 'EGP')
        readers_accept(result)

    def test_prices_keep_the_recorded_currency_or_take_the_one_asked(self):
        rec = records(None, c_row(show_price=True, currency='USD'))
        self.assertEqual(plan(rec, show_prices=True, show_images=False).c_value['currency'], 'USD')
        self.assertEqual(plan(rec, show_prices=True, show_images=False, currency='SAR').c_value['currency'], 'SAR')

    def test_prices_off_record_no_currency(self):
        rec = records(None, c_row(show_price=True, currency='USD'))
        result = plan(rec, show_prices=False, show_images=True, currency='USD')
        self.assertIsNone(result.c_value['currency'])
        self.assertTrue(result.c_value['show_image'])
        readers_accept(result)

    def test_unknown_currency_is_refused(self):
        with self.assertRaises(HTTPException) as caught:
            plan(records(), show_prices=True, show_images=False, currency='XYZ')
        self.assertEqual(caught.exception.status_code, 422)

    def test_a_pre_v4_policy_is_re_recorded_as_v4_keeping_prices_and_photos(self):
        rec = records(p_row([A]), c_row(cards.SCHEMA_V3, [A], show_price=True, show_image=True, currency='EGP'))
        result = plan(rec, changes=[(B, True)])
        c = result.c_value
        self.assertEqual(c['schema'], cards.SCHEMA_V5)
        self.assertEqual((c['show_price'], c['show_image'], c['currency']), (True, True, 'EGP'))
        self.assertEqual((c['show_description'], c['show_availability']), (True, True))
        details = s.audit_details(rec, result)
        self.assertEqual(details['previous_schema'], cards.SCHEMA_V3)
        self.assertEqual(details['wording'], s.WORDING)
        self.assertEqual(details['consent_version'], cards.SCHEMA_V5)


class AlignmentTests(unittest.TestCase):
    def test_the_first_write_aligns_c_to_p(self):
        # P has A and B; C has A and Z: B has no working address and Z is not on the site.
        rec = records(p_row([A, B], [CAT, CAT2]), c_row(products=[A, Z], show_price=True, currency='EGP'))
        result = plan(rec, show_prices=True, show_images=False)
        self.assertEqual(result.c_value['products'], [str(A), str(B)])
        self.assertEqual(result.p_value['products'], [str(A), str(B)])
        self.assertEqual(result.aligned_into_c, [B])
        self.assertIn(Z, result.cleaned)

    def test_view_reports_needs_align_until_then(self):
        rec = records(p_row([A, B]), c_row(products=[A, Z]))
        db = MagicMock()
        db.scalar = AsyncMock(side_effect=[4, 1])
        with patch.object(s, 'active_filing', filing({A, B, C, Z})):
            out = run(s.view(db, T, rec))
        self.assertEqual(out['on_site'], [str(A), str(B)])
        self.assertEqual(out['needs_align'], sorted([str(B), str(Z)]))
        self.assertFalse(out['public_ready'])
        self.assertEqual(out['counts'], {'active': 4, 'on_site': 2, 'no_photo': 1})
        self.assertEqual(out['limit'], 200)

    def test_aligned_v4_is_public_ready(self):
        rec = records(p_row([A]), c_row(products=[A]))
        db = MagicMock()
        db.scalar = AsyncMock(side_effect=[1, 0])
        with patch.object(s, 'active_filing', filing({A})):
            out = run(s.view(db, T, rec))
        self.assertEqual(out['needs_align'], [])
        self.assertTrue(out['public_ready'])

    def test_a_pre_v4_policy_is_not_public_ready(self):
        rec = records(p_row([A]), c_row(cards.SCHEMA_V3, [A]))
        db = MagicMock()
        db.scalar = AsyncMock(side_effect=[1, 0])
        with patch.object(s, 'active_filing', filing({A})):
            out = run(s.view(db, T, rec))
        self.assertEqual(out['recorded_schema'], cards.SCHEMA_V3)
        self.assertFalse(out['public_ready'])


class ExactSelectionTests(unittest.TestCase):
    """The build's "all_active": exactly these products, replacing today's list."""

    def test_exact_replaces_the_list(self):
        rec = records(p_row([A, Z]), c_row(products=[A, Z]))
        result = plan(rec, exact=[A, B, GONE], show_prices=True, show_images=True)
        self.assertEqual(result.on_site, [A, B])
        self.assertEqual(result.dropped_inactive, [GONE])
        self.assertEqual(set(result.changed), {B, Z})
        self.assertEqual(result.unchanged, [A])
        self.assertEqual(result.c_value['products'], [str(A), str(B)])


class WriteTests(unittest.TestCase):
    def test_new_rows_are_added(self):
        db = MagicMock()
        rec = records()
        result = plan(rec, changes=[(A, True)])
        run(s.write_records(db, T, rec, result))
        keys = sorted(call.args[0].key for call in db.add.call_args_list)
        self.assertEqual(keys, sorted([provider.SETTING_KEY, cards.SETTING_KEY]))

    def test_existing_rows_are_updated_and_an_empty_p_is_not_created(self):
        db = MagicMock()
        c = c_row()
        rec = records(None, c)
        result = plan(rec, show_prices=False, show_images=True)
        run(s.write_records(db, T, rec, result))
        db.add.assert_not_called()
        self.assertTrue(json.loads(c.value)['show_image'])


class FlagTests(unittest.TestCase):
    def test_flag_lists(self):
        with patch.object(simple_flag.settings, 'SIMPLE_STUDIO_WORKSPACES', ''):
            self.assertFalse(simple_flag.workspace_flagged('wirya'))
        with patch.object(simple_flag.settings, 'SIMPLE_STUDIO_WORKSPACES', ' Wirya , other'):
            self.assertTrue(simple_flag.workspace_flagged('wirya'))
            self.assertFalse(simple_flag.workspace_flagged('third'))
            self.assertFalse(simple_flag.workspace_flagged(None))
        with patch.object(simple_flag.settings, 'SIMPLE_STUDIO_WORKSPACES', '*'):
            self.assertTrue(simple_flag.workspace_flagged('anything'))

    def test_no_workspace_is_off(self):
        with patch.object(simple_flag.settings, 'SIMPLE_STUDIO_WORKSPACES', '*'):
            token = current_tenant_id.set(None)
            try:
                self.assertFalse(run(simple_flag.simple_studio_enabled(MagicMock())))
            finally:
                current_tenant_id.reset(token)


# ── Routes ───────────────────────────────────────────────────────────────────────────────────

BODY = {'consent_version': cards.SCHEMA_V5, 'wording': s.WORDING,
        'changes': [{'product_id': str(A), 'on_site': True}]}
DISPLAY = {'consent_version': cards.SCHEMA_V5, 'wording': s.WORDING, 'show_prices': True, 'show_images': True}
PATH = '/site/module-settings/inventory/simple'


class RouteTests(unittest.TestCase):
    def setUp(self):
        from app.activities.general.modules.inventory.storefront.router import router

        self.perms = {'site.manage', 'inventory'}
        self.flag = True
        self.db = MagicMock()
        self.db.execute = AsyncMock()
        self.db.commit = AsyncMock()
        self.db.scalar = AsyncMock(return_value=0)
        self.rec = records(p_row([B], [CAT2]), c_row(cards.SCHEMA_V3, [B]))
        app = FastAPI()

        @app.middleware('http')
        async def bind(request, call_next):
            token = current_tenant_id.set(T)
            try:
                return await call_next(request)
            finally:
                current_tenant_id.reset(token)

        async def user():
            return SimpleNamespace(id=uuid.uuid4(), full_name='Owner', tenant_id=T,
                                   effective_permissions=frozenset(self.perms))

        async def db():
            yield self.db

        app.dependency_overrides[get_current_user] = user
        app.dependency_overrides[get_db] = db
        app.include_router(router)
        self.client = TestClient(app)
        self.audit = AsyncMock()

        async def enabled(*_):
            return self.flag

        async def load(*_):
            # Read the rows again, as the route's second read after a write does.
            self.rec = records(self.rec.p_row, self.rec.c_row)
            return self.rec

        self.patches = [
            patch('app.platform.site.simple_flag.simple_studio_enabled', enabled),
            patch.object(s, 'get_active_modules', AsyncMock(return_value=['inventory'])),
            patch.object(s, 'load_records', load),
            patch.object(s, 'active_filing', filing({A, B, C, Z})),
            patch('app.platform.audit.service.log', self.audit),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()

    def test_flag_off_is_404_for_every_endpoint(self):
        self.flag = False
        self.assertEqual(self.client.get(PATH).status_code, 404)
        self.assertEqual(self.client.get(PATH + '/products').status_code, 404)
        self.assertEqual(self.client.put(PATH + '/products', json=BODY).status_code, 404)
        self.assertEqual(self.client.put(PATH + '/display', json=DISPLAY).status_code, 404)

    def test_missing_permissions_are_403(self):
        for perms in ({'site.manage'}, {'inventory'}, set()):
            self.perms = perms
            self.assertEqual(self.client.get(PATH).status_code, 403, perms)
            self.assertEqual(self.client.put(PATH + '/products', json=BODY).status_code, 403, perms)
            self.assertEqual(self.client.put(PATH + '/display', json=DISPLAY).status_code, 403, perms)
        self.db.commit.assert_not_awaited()

    def test_stale_consent_version_or_wording_is_409(self):
        for patch_ in ({'consent_version': cards.SCHEMA_V3}, {'wording': 'mizan.simple-studio.products.v0'}):
            res = self.client.put(PATH + '/products', json={**BODY, **patch_})
            self.assertEqual(res.status_code, 409)
            self.assertEqual(res.json()['detail'], s.STALE_TEXT)
            self.assertEqual(self.client.put(PATH + '/display', json={**DISPLAY, **patch_}).status_code, 409)
        self.db.commit.assert_not_awaited()

    def test_body_bounds(self):
        dup = {**BODY, 'changes': [{'product_id': str(A), 'on_site': True}, {'product_id': str(A), 'on_site': False}]}
        self.assertEqual(self.client.put(PATH + '/products', json=dup).status_code, 422)
        self.assertEqual(self.client.put(PATH + '/products', json={**BODY, 'changes': []}).status_code, 422)
        self.assertEqual(self.client.put(PATH + '/products', json={**BODY, 'extra': 1}).status_code, 422)
        loose = {**BODY, 'changes': [{'product_id': str(A), 'on_site': 'yes'}]}
        self.assertEqual(self.client.put(PATH + '/products', json=loose).status_code, 422)

    def test_switch_on_writes_audits_and_commits(self):
        res = self.client.put(PATH + '/products', json={**BODY, 'changes': [
            {'product_id': str(A), 'on_site': True}, {'product_id': str(GONE), 'on_site': True}]})
        self.assertEqual(res.status_code, 200, res.text)
        self.assertEqual(res.json(), {'on_site_count': 2, 'changed': [str(A)], 'unchanged': [],
                                      'dropped_inactive': [str(GONE)], 'categories_added': [str(CAT), str(SUB)]})
        self.assertEqual(json.loads(self.rec.p_row.value)['products'], [str(B), str(A)])
        recorded = json.loads(self.rec.c_row.value)
        self.assertEqual(recorded['products'], [str(B), str(A)])
        self.assertEqual(recorded['schema'], cards.SCHEMA_V5)
        self.db.commit.assert_awaited_once()
        args = self.audit.await_args.args
        self.assertEqual(args[1:3], ('site_product_visibility', 'update'))
        self.assertEqual(args[6]['previous_schema'], cards.SCHEMA_V3)
        self.assertEqual(args[6]['wording'], s.WORDING)

    def test_display_returns_the_get_shape(self):
        res = self.client.put(PATH + '/display', json={**DISPLAY, 'currency': 'USD'})
        self.assertEqual(res.status_code, 200, res.text)
        out = res.json()
        self.assertEqual((out['show_prices'], out['show_images'], out['currency']), (True, True, 'USD'))
        self.assertEqual(out['recorded_schema'], cards.SCHEMA_V5)
        self.assertEqual(self.audit.await_args.args[1], 'site_product_display')

    def test_get_shape(self):
        out = self.client.get(PATH).json()
        self.assertEqual(set(out), {'consent_version', 'wording', 'recorded_schema', 'show_prices', 'show_images',
                                    'currency', 'on_site', 'counts', 'limit', 'needs_align', 'public_ready'})
        self.assertEqual(out['consent_version'], cards.SCHEMA_V5)
        self.assertEqual(out['wording'], s.WORDING)

    def test_list_filter_is_bounded(self):
        self.assertEqual(self.client.get(PATH + '/products?filter=everything').status_code, 422)
        self.assertEqual(self.client.get(PATH + '/products?per_page=101').status_code, 422)


if __name__ == '__main__':
    unittest.main()
