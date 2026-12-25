"""Phase 3 dynamic templates: URL-selected current-record bindings and
route-category collection source (docs/studio-gap-register.md).

Real models and real SQLAlchemy statements over a mocked session; not a live
database integration. Pins: route-selected reads require a RECORDED v4 policy
for every audience (v0-v3 wordings never named URL-selected retrieval); the
record id comes only from SourceContext.route_item (server-set from the
validated URL segment); absent route items resolve to None (element hides);
revoked/unconsented/inactive records fail closed; the category_products
collection is empty without a route item and otherwise delegates to the v4
category gate.
"""
import json
import unittest
import uuid
from unittest.mock import AsyncMock, MagicMock

import os, sys
from pathlib import Path
os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.models.registry import load_all_models
load_all_models()
from app.activities.general.modules.inventory.storefront import cards as c
from app.activities.general.modules.inventory.storefront import provider as p
from app.framework import manifest
from app.framework.storefront_runtime import SourceContext, SourceUnavailable
from app.platform.site.storefront.item_bindings import ScopedItems
from app.platform.tenancy.context import current_tenant_id

A = uuid.UUID('a1b975ac-32ac-4813-9b35-e43069616c5f')
P1 = uuid.UUID('b2c075bd-43bd-5924-a645-d53079717d60')
P2 = uuid.UUID('c3d186ce-54ce-6a35-b756-e64180828e71')
CAT = uuid.UUID('d4e297df-65df-7b46-c867-f75291939f82')


def policy(schema, products, **kw):
    value = {'schema': schema, 'products': [str(x) for x in products],
             'show_price': kw.get('show_price', False),
             'show_image': kw.get('show_image', False),
             'currency': kw.get('currency')}
    if schema == c.SCHEMA_V4:
        value['show_description'] = kw.get('show_description', False)
    return json.dumps(value)


def publication(categories, products=()):
    return json.dumps({'schema': p.SCHEMA, 'products': [str(x) for x in products],
                       'categories': [str(x) for x in categories]})


def first_row(*values):
    r = MagicMock()
    r.first.return_value = values
    return r


def all_rows(*rows_):
    r = MagicMock()
    r.all.return_value = list(rows_)
    return r


def route_binding(field, on_missing='hide'):
    return {'mode': 'route', 'module': 'inventory', 'source': 'products',
            'field': field, 'on_missing': on_missing}


class RouteItemReadTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.t = current_tenant_id.set(A)
        self.ctx = SourceContext(A, 'en', frozenset({'inventory'}), route_item=str(P1))

    async def asyncTearDown(self):
        current_tenant_id.reset(self.t)

    def db(self, scalars=(), result=None, catalogue=None):
        db = AsyncMock()
        rows = list(scalars)
        # The catalogue selection is the site's one product gate, so every read
        # takes a second settings row unless the test supplied one itself.
        if not any('"categories"' in str(x) for x in rows):
            rows.append(publication([], catalogue if catalogue is not None else (P1,)))
        db.scalar = AsyncMock(side_effect=rows)
        db.execute = AsyncMock(return_value=result if result is not None else first_row())
        return db

    async def test_v4_recorded_consent_reads_the_url_selected_record(self):
        db = self.db(scalars=[policy(c.SCHEMA_V4, [P1])], result=first_row(P1, 'Screen', None))
        item = await c.read_route_item(db, self.ctx, str(P1), ('name',))
        self.assertEqual(item['name'], 'Screen')

    async def test_older_recorded_wordings_never_authorize_url_selected_reads(self):
        for schema in (c.SCHEMA, c.SCHEMA_V1, c.SCHEMA_V2, c.SCHEMA_V3):
            db = self.db(scalars=[policy(schema, [P1])], result=first_row(P1, 'Screen', None))
            self.assertIsNone(await c.read_route_item(db, self.ctx, str(P1), ('name',)))
            db.execute.assert_not_called()

    async def test_an_approved_item_shows_the_name_in_each_page_language(self):
        # The consent covers the product name in every language recorded for it,
        # including an English name entered AFTER the approval was saved: the
        # owner types it in their own ERP, so serving it is their intent, not a
        # new disclosure (docs/studio-consent-scope-v4-name-languages.md).
        recorded = policy(c.SCHEMA_V4, [P1])
        en = SourceContext(A, 'en', frozenset({'inventory'}), route_item=str(P1))
        ar = SourceContext(A, 'ar', frozenset({'inventory'}), route_item=str(P1))
        row = first_row(P1, '\u0634\u0627\u0634\u0629', 'Screen')
        item_en = await c.read_route_item(self.db(scalars=[recorded], result=row), en, str(P1), ('name',))
        item_ar = await c.read_route_item(self.db(scalars=[recorded], result=row), ar, str(P1), ('name',))
        self.assertEqual(item_en['name'], 'Screen')
        self.assertEqual(item_ar['name'], '\u0634\u0627\u0634\u0629')

    async def test_both_names_come_only_when_asked_for(self):
        # E1-06: a site order's line keeps the product's name and its English name. They are the
        # name consent's two languages, read only by a caller that asks; a binding cannot ask
        # (item_bindings._FIELD_TARGETS has no 'names').
        recorded = policy(c.SCHEMA_V4, [P1])
        en = SourceContext(A, 'en', frozenset({'inventory'}), route_item=str(P1))
        row = first_row(P1, ' \u0634\u0627\u0634\u0629 ', 'Screen')
        item = await c.read_route_item(self.db(scalars=[recorded], result=row), en, str(P1), ('name', 'names'))
        self.assertEqual(item['names'], {'name': '\u0634\u0627\u0634\u0629', 'name_en': 'Screen'})
        none = await c.read_route_item(self.db(scalars=[recorded], result=first_row(P1, 'X', '  ')), en, str(P1),
                                       ('name', 'names'))
        self.assertEqual(none['names'], {'name': 'X', 'name_en': None})
        plain = await c.read_route_item(self.db(scalars=[recorded], result=row), en, str(P1), ('name',))
        self.assertNotIn('names', plain)
        from app.platform.site.storefront import item_bindings
        self.assertNotIn('names', item_bindings._FIELD_TARGETS)

    async def test_a_product_outside_the_approval_never_appears(self):
        db = self.db(scalars=[policy(c.SCHEMA_V4, [P1])])
        self.assertIsNone(await c.read_route_item(db, self.ctx, str(P2), ('name',)))

    async def test_public_audience_also_requires_v4(self):
        ctx = SourceContext(A, 'en', frozenset({'inventory'}), audience='public', route_item=str(P1))
        db = self.db(scalars=[policy(c.SCHEMA_V3, [P1])])
        self.assertIsNone(await c.read_route_item(db, ctx, str(P1), ('name',)))
        db2 = self.db(scalars=[policy(c.SCHEMA_V4, [P1])], result=first_row(P1, 'Screen', None))
        self.assertIsNotNone(await c.read_route_item(db2, ctx, str(P1), ('name',)))

    async def test_unconsented_inactive_and_missing_records_hide(self):
        db = self.db(scalars=[policy(c.SCHEMA_V4, [P2])], catalogue=[])
        self.assertIsNone(await c.read_route_item(db, self.ctx, str(P1), ('name',)))
        db_out = self.db(scalars=[policy(c.SCHEMA_V4, [P1])], catalogue=[P2])
        self.assertIsNone(await c.read_route_item(db_out, self.ctx, str(P1), ('name',)))
        no_row = MagicMock()
        no_row.first.return_value = None
        db2 = self.db(scalars=[policy(c.SCHEMA_V4, [P1])], result=no_row)
        self.assertIsNone(await c.read_route_item(db2, self.ctx, str(P1), ('name',)))

    async def test_malformed_identity_and_fields_fail_closed(self):
        db = self.db()
        with self.assertRaises(SourceUnavailable):
            await c.read_route_item(db, self.ctx, 'not-a-uuid', ('name',))
        with self.assertRaises(SourceUnavailable):
            await c.read_route_item(db, self.ctx, str(P1), ('cost',))

    async def test_description_selected_only_after_explicit_optin(self):
        db = self.db(scalars=[policy(c.SCHEMA_V4, [P1])], result=first_row(P1, 'Screen', None))
        item = await c.read_route_item(db, self.ctx, str(P1), ('description',))
        self.assertIsNone(item['description'])
        sql = str(db.execute.call_args[0][0])
        self.assertNotIn('description', sql)
        db2 = self.db(scalars=[policy(c.SCHEMA_V4, [P1], show_description=True)],
                      result=first_row(P1, 'Screen', None, 'Long text', None))  # no English (E1-06)
        item2 = await c.read_route_item(db2, self.ctx, str(P1), ('description',))
        self.assertEqual(item2['description'], 'Long text')
        self.assertIn('description', str(db2.execute.call_args[0][0]))


class RouteBindingResolveTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.t = current_tenant_id.set(A)

    async def asyncTearDown(self):
        current_tenant_id.reset(self.t)

    async def test_route_binding_validates_and_resolves_from_context_route_item(self):
        ctx = SourceContext(A, 'en', frozenset({'inventory'}), route_item=str(P1))
        items = ScopedItems(AsyncMock())
        items.validate(ctx, route_binding('name'), 'text')
        db = AsyncMock()
        db.scalar = AsyncMock(side_effect=[policy(c.SCHEMA_V4, [P1]), publication([], [P1])])
        db.execute = AsyncMock(return_value=first_row(P1, 'Screen', None))
        value = await ScopedItems(db).resolve(ctx, route_binding('name'), 'text')
        self.assertEqual(value, 'Screen')

    async def test_route_bound_price_reads_like_the_cards_in_each_language(self):
        # Acceptance run, 22 Dec 2026: the Arabic product page read "37,495 EGP" while the
        # cards on the same site read "265 ج.م". The bound price uses the cards' formatting.
        from unittest.mock import patch
        price = {'schema': 'mizan.money.experimental.v0', 'amount': '37495.00', 'currency': 'EGP'}
        read = AsyncMock(return_value={'price': price})
        with patch.object(c, 'read_route_item', new=read):
            ar = SourceContext(A, 'ar', frozenset({'inventory'}), route_item=str(P1))
            self.assertEqual(await ScopedItems(AsyncMock()).resolve(ar, route_binding('price'), 'html'),
                             '<p><bdi dir="auto">37,495 ج.م</bdi></p>')
            en = SourceContext(A, 'en', frozenset({'inventory'}), route_item=str(P1))
            self.assertEqual(await ScopedItems(AsyncMock()).resolve(en, route_binding('price'), 'html'),
                             '<p><bdi dir="auto">37,495 EGP</bdi></p>')

    async def test_route_binding_hides_without_a_route_item(self):
        ctx = SourceContext(A, 'en', frozenset({'inventory'}))
        db = AsyncMock()
        self.assertIsNone(await ScopedItems(db).resolve(ctx, route_binding('name'), 'text'))
        db.scalar.assert_not_called()

    async def test_route_binding_validate_rejects_foreign_sources(self):
        ctx = SourceContext(A, 'en', frozenset({'inventory'}), route_item=str(P1))
        with self.assertRaises(SourceUnavailable):
            ScopedItems(AsyncMock()).validate(ctx, route_binding('cost'), 'text')
        with self.assertRaises(SourceUnavailable):
            ScopedItems(AsyncMock()).validate(ctx, {**route_binding('name'), 'module': 'billing'}, 'text')


class CategoryProductsProviderTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.t = current_tenant_id.set(A)

    async def asyncTearDown(self):
        current_tenant_id.reset(self.t)

    async def test_empty_without_route_item(self):
        db = AsyncMock()
        provider = p.category_products_provider(db)
        self.assertEqual(await provider.read(SourceContext(A, 'en', frozenset({'inventory'})), 5), [])
        db.scalar.assert_not_called()

    async def test_route_category_delegates_to_the_v4_gate(self):
        db = AsyncMock()
        db.scalar = AsyncMock(side_effect=[policy(c.SCHEMA_V4, [P1]), publication([CAT], [P1])])
        db.execute = AsyncMock(return_value=all_rows((P1, 'Screen', None)))
        provider = p.category_products_provider(db)
        ctx = SourceContext(A, 'en', frozenset({'inventory'}), route_item=str(CAT))
        rows = await provider.read(ctx, 5)
        self.assertEqual(rows, [{'item_key': str(P1), 'name': 'Screen', 'price': None, 'image': None}])

    async def test_contract_shape_is_valid_and_bounded(self):
        from app.framework.storefront_collections import collection_problems
        self.assertEqual(collection_problems(p._CATEGORY_PRODUCTS_CONTRACT), [])


class RouteEnvelopeShapeTests(unittest.TestCase):
    def test_v2_item_envelope_and_description_field(self):
        ok = {'schema': manifest.PAGE_BINDINGS_ROUTE_SCHEMA,
              'content': {'en': {'html': route_binding('description')}}}
        self.assertEqual(manifest.page_binding_problems(ok, 'text'), [])
        self.assertNotEqual(manifest.page_binding_problems(ok, 'heading'), [])
        pinned = {'schema': manifest.PAGE_BINDINGS_ROUTE_SCHEMA,
                  'content': {'en': {'text': {**route_binding('name'), 'item_key': str(P1)}}}}
        self.assertNotEqual(manifest.page_binding_problems(pinned, 'heading'), [])

    def test_v2_category_repeat_declaration(self):
        def decl(category):
            return {'schema': manifest.PAGE_REPEAT_CATEGORY_SCHEMA, 'slots': {'heading': 'name'},
                    'content': {'en': {'module': 'inventory', 'source': 'category_products',
                                       'category': category, 'limit': 12, 'on_missing': 'hide'}}}
        # The visitor URL's category, or one category chosen in the Studio.
        self.assertEqual(manifest.page_repeat_problems(decl('route'), 'column'), [])
        self.assertEqual(manifest.page_repeat_problems(decl(str(CAT)), 'column'), [])
        for bad in ('../../etc/passwd', '', str(CAT).upper(), str(CAT)[:-1],
                    str(CAT) + 'x', None, 7, [str(CAT)]):
            self.assertNotEqual(manifest.page_repeat_problems(decl(bad), 'column'), [],
                                'accepted a bad category: %r' % (bad,))

    def test_route_item_context_requires_a_uuid(self):
        SourceContext(A, 'en', frozenset({'inventory'}), route_item=str(P1))
        with self.assertRaises(SourceUnavailable):
            SourceContext(A, 'en', frozenset({'inventory'}), route_item='../../etc')


if __name__ == '__main__':
    unittest.main()


class ChosenCategoryRepeatTests(unittest.IsolatedAsyncioTestCase):
    """A category chosen in the Studio: the v2 declaration carries one category
    id instead of the literal "route", so the same repeating card works on a
    page with no /c/<id> link. The provider keeps its own consent gate; the
    expander only moves the id into the source context's route item, which
    read_category_products already validates against the v4 policy and the
    publication allowlist."""

    def test_chosen_category_becomes_the_route_item(self):
        from app.platform.site.storefront import collection_projection as cp
        plan = {'module': 'inventory', 'source': 'category_products',
                'category': str(CAT), 'limit': 4, 'on_missing': 'hide'}
        ctx = SourceContext(A, 'en', frozenset({'inventory'}))
        self.assertEqual(cp._read_context(ctx, plan).route_item, str(CAT))

    def test_route_plan_keeps_the_context_route_item(self):
        from app.platform.site.storefront import collection_projection as cp
        plan = {'module': 'inventory', 'source': 'category_products',
                'category': 'route', 'limit': 4, 'on_missing': 'hide'}
        ctx = SourceContext(A, 'en', frozenset({'inventory'}))
        self.assertIsNone(cp._read_context(ctx, plan).route_item)
        on_route = SourceContext(A, 'en', frozenset({'inventory'}), route_item=str(CAT))
        self.assertEqual(cp._read_context(on_route, plan).route_item, str(CAT))
